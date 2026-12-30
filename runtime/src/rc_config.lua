-- rc_config: every tunable of the runtime (plan.md section 6.2).
-- To override without editing this file, define a global table `RetroCampaignConfig`
-- before RetroCampaign.lua loads (same shape as RC.config; only the keys to change).

RC = RC or {}
RC.VERSION = "0.6.0"
RC.DATA_FORMAT = 1
RC.SAVE_FORMAT = 1

RC.config = {
	-- Debug output (plan rule 8, fix-plan B6): true logs every D.debug line and the
	-- per-event detail lines (each convoy, purchase, counter-battery shot, wreck sweep,
	-- line move); the default keeps the log to the starts, captures, warnings, errors
	-- and the half-hourly [RC] stats block. A public server leaves it off.
	DEBUG = false,

	-- (No turns any more, owner 2026-11-28: "the campaign should be dynamic at all times".
	-- Income, production, purchases, deliveries and repairs run on the economy clock;
	-- the 6 h are only the mission restart, `restart.hours`. Retribution's per-turn
	-- numbers are rates per economy.rateHours.)

	-- World spawn (Phase 1: the whole turn-zero world is spawned; the spawn bubble is Phase 6).
	spawnWorld = true,
	spawnGroupsPerTick = 8, -- groups or statics created per scheduler call (at most)
	-- ...and a call stops once it has used this much time (at least one object each).
	-- Owner's Syria North run: waking an area took 365 ms per call on average. 0 = off.
	spawnBudgetMs = 40,

	-- Wreck clean-up (owner: the campaign got laggier as it ran). Where a campaign unit
	-- or aircraft died, or a fire mission landed, DCS's world.removeJunk clears wrecks,
	-- debris and craters in a `radius` sphere once the place is minAgeSeconds old and
	-- no player is within playerDistance. Checked every checkSeconds; places closer
	-- than mergeRadius count as one; at most maxPoints wait.
	cleanup = { enabled = true, checkSeconds = 300, minAgeSeconds = 600, playerDistance = 3000, radius = 600,
		mergeRadius = 500, maxPoints = 300 },
	spawnTickSeconds = 0.5,
	-- Timer phases (rc_dcs D.every; owner's dcs.log 2026-12-02: the jobs that share a
	-- period ran in the same frame every minute, then ANTIFREEZE). spreadPhases gives each
	-- repeating job of minPeriodSeconds or more its own first-run offset, at most
	-- maxOffsetSeconds, so they run in different frames. false = all start together (old).
	timers = { spreadPhases = true, minPeriodSeconds = 5, maxOffsetSeconds = 30 },
	-- Event handlers (rc_events). DCS's world.onEvent calls every handler of every script
	-- and server hook in turn, unprotected: one that fails stops the handlers after it for
	-- that event and makes the spawn call that raised the event fail (owner's dcs.log
	-- 2026-12-23: a server hook's handler failed 444 times; 36 parked statics "failed").
	-- protectHandlers runs each handler protected; a failing one is named once in the log
	-- (with the event) and counted in the stats line. false = DCS's own dispatch (old).
	events = { protectHandlers = true },
	groundSkill = "High",
	faceEnemy = true, -- SAM and EWR sites (and mobile SAMs) spawn facing the nearest enemy base (rc_world)
	spawnDeadStatics = true, -- destroyed buildings come back as wrecks after a restart

	-- Persistence (plan section 13). Needs io and lfs (desanitized MissionScripting.lua).
	persistence = {
		enabled = true,
		folder = "Missions/Saves", -- inside lfs.writedir(): Saved Games/DCS/Missions/Saves
		-- Autosave when something changed. Each save is 12 to 14 ms and about 1 MB of
		-- garbage on a big campaign (Dust To Dust), and the state changes nearly every
		-- minute, so this is the real save rate. A capture is saved at once, and a turn,
		-- a banked player and a shop order within soonSeconds; a crash loses at most this
		-- long of deaths and stock changes.
		saveSeconds = 300,
		soonSeconds = 10,
		backups = 3, -- rotated copies kept (owner, 2026-11-28: was 10; older ones are deleted)
		backupMinutes = 60, -- a new backup this often, and one at every start
	},

	-- The economy clock (rc_economy): every tickSeconds of campaign time a side earns
	-- income and its sites make fuel and ammo, pro rata of the per-rateHours rates
	-- (Retribution's per-turn numbers), so a strike shows within minutes. Strength
	-- recovery and pilots follow the same rates. Purchases (rc_procurement) run every
	-- procurement.checkSeconds; the front cycle (battle impact, new formations) every
	-- frontCycleMinutes. The clock only runs while the mission runs.
	economy = {
		enabled = true,
		tickSeconds = 300,
		rateHours = 6, -- Retribution's per-turn income, production and recovery are per this many hours
		maxTickSeconds = 1800, -- one tick never pays more than this much time (a long pause)
		frontCycleMinutes = 30,
		runwayRepairMinutes = 240, -- a cratered runway is back after this (Retribution: 4 turns), x repair factor
		groundDeliveryMinutes = 60, -- a bought vehicle is ready to leave its rear base after this
		balanceLogMinutes = 60, -- the per-side balance line in the log
		-- Strength recovery per rateHours for a base on a front. Retribution has +0.2 for
		-- every (blue) base, which would pull the line back to the middle each turn.
		frontRecovery = 0.05,
		-- Losing-side boost (idea from Pretense): a side whose share of the land bases
		-- has fallen below its share at the campaign start gets (start share - share
		-- now) x lossCompensation more income per turn, at most lossCompensationMax
		-- (0.15 = +15 %). Nothing at the start. 0 switches it off.
		lossCompensation = 1.25,
		lossCompensationMax = 0.15,
	},

	-- Purchases (rc_procurement), every checkSeconds for each side: runway repairs, the
	-- commander's aircraft requests, replacements for lost aircraft (restock), ground
	-- reinforcements for the fronts that need them most, transports.
	procurement = {
		checkSeconds = 600,
		-- Restock (balance review B1): a squadron below the strength it started the
		-- campaign with is refilled from the budget, a pair at a time, the commander's
		-- priorities first (main effort, defensive priority, tasks it is short of, worst
		-- losses). A bought aircraft arrives after deliveryMinutes (x the difficulty's
		-- delivery factor) at a base that still has fuel and, for planes, a runway.
		restock = { enabled = true, deliveryMinutes = 90, retryMinutes = 10, maxPerCheck = 6 },
		-- No new vehicles for a front base below this supply level: they would stand idle
		-- (rc_theater.supplyFactor), so the money goes to supplies, aircraft or later.
		reinforceMinSupply = 0.4,
		-- Rear bases send their line vehicles, all but `keep`, to the front bases of their side
		-- that have less than `below` x the vehicles they can field: at most perCheck a check,
		-- on the road `minutes` later. (Red's seven rear bases on The Ramtha Line sat on 63
		-- vehicles while its front ran dry. In the simulator, 4 players and 90 minutes: red's
		-- main front had nobody for 1 minute instead of 26. Sent once the front was already
		-- weak, below = 0.6, they came too late.)
		reserves = { enabled = true, below = 1.5, keep = 4, perCheck = 40, minutes = 2 },
		-- Bought supplies (a side short of fuel or ammo at a front base): delivered after
		-- deliveryMinutes to the base that supplies it (so convoys still carry it, and
		-- players can cut them off), or to the base itself if none. At most tonsPerCheck
		-- per check and maxBudgetShare of the budget. Dearer than making it: a factory
		-- a player destroys costs the enemy money as well as ammo.
		supply = { enabled = true, below = 0.5, ammoCostPerTon = 0.5, fuelCostPerTon = 0.1, tonsPerCheck = 120,
			maxBudgetShare = 0.5, deliveryMinutes = 60 },
	},

	-- Difficulty and player-count stages (rc_balance; balance review B4/B5; ideas from
	-- Foothold's stage tables). `difficulty`: how hard the war is for the players.
	-- `playerSide`: the side players fly for (Retribution: blue); the other side is the
	-- AI side and gets the difficulty's strength. "both": PvP, no presets.
	balance = {
		enabled = true,
		difficulty = "medium", -- "easy", "medium" or "hard"
		playerSide = "blue",
		-- Pressure from the AI side, by active players on the other side (the first row
		-- is also both sides with nobody on). attack/cap: packages queued or flying;
		-- aircraft: AI aircraft queued or in the air; extras: helicopter CAS and troop lifts.
		-- The row for 4-5 players is the old fixed caps.
		stages = {
			{ players = 0, attack = 1, cap = 1, aircraft = 8, extras = 1 },
			{ players = 1, attack = 2, cap = 1, aircraft = 12, extras = 1 },
			{ players = 2, attack = 3, cap = 2, aircraft = 16, extras = 2 },
			{ players = 4, attack = 4, cap = 2, aircraft = 24, extras = 2 },
			{ players = 6, attack = 6, cap = 3, aircraft = 32, extras = 3 },
			{ players = 10, attack = 8, cap = 4, aircraft = 40, extras = 3 },
			{ players = 16, attack = 10, cap = 5, aircraft = 48, extras = 4 },
		},
		defaultStage = 4, -- (the row above that is the old caps)
		groundPerStage = 0.05, -- each stage above defaultStage: +5 % front reserve for the AI side
		-- The AI side answers what the players do (owner, 2026-12-30: "players would also be
		-- doing strikes, clearing sams, and bombing armor groups away from the front, and the
		-- red ai commander should match that to makeup the balance").
		--   air     what the players destroyed lately (it halves in halfLifeMinutes; at least
		--           minDeeds) by kind of job is the share of each kind of attack the commander
		--           plans and launches, `floor` at least for each.
		--   losses  for each front vehicle lost beyond the enemy's losses (maxBehind counted at
		--           most) `share` come again: free, at most perCheck a check, `minutes` later
		--           by road from the base behind the front, up to `below` x what it can field.
		--   line    one more line group than frontfocus.evenMargin for every behindPerGroup of
		--           them, extraGroups at most. The commander's stances count these losses too.
		--   gather  with less than gatherBelow of the enemy's line the reserve is not fed in
		--           group by group: it waits for gatherUnits vehicles and up to gatherGroups
		--           groups leave together.
		-- In the simulator (6 players, 3 hours) red's main line had 20 vehicles on average
		-- against blue's 27, without it and procurement.reserves 4 against 21.
		answer = { enabled = true, halfLifeMinutes = 30, minDeeds = 3, floor = 0.1, maxBehind = 80, share = 2.5,
			minutes = 10, below = 1.6, perCheck = 36, extraGroups = 6, behindPerGroup = 6,
			gatherGroups = 6, gatherUnits = 12, gatherBelow = 0.7 },
		-- The players' side's own AI, by its own active players: a lone pilot gets help,
		-- a full server keeps the targets for the players.
		support = {
			{ players = 1, attack = 4, cap = 2, aircraft = 16, extras = 2 },
			{ players = 2, attack = 4, cap = 2, aircraft = 16, extras = 2 },
			{ players = 4, attack = 3, cap = 2, aircraft = 14, extras = 2 },
			{ players = 6, attack = 2, cap = 1, aircraft = 12, extras = 1 },
			{ players = 10, attack = 1, cap = 1, aircraft = 10, extras = 1 },
		},
		-- pressure: x the AI side's stage; support: x the players' side's support;
		-- income/production: the AI side's; delivery/repair/convoy: x the AI side's times;
		-- lowPlayerRepair: extra AI repair time while fewer than lowPlayerCount players are on.
		presets = {
			easy = { pressure = 0.75, support = 1.5, income = 0.8, production = 0.8, delivery = 1.67, repair = 1.5,
				convoy = 1.25, lowPlayerRepair = 0.25 },
			medium = { pressure = 1, support = 1, income = 1, production = 1, delivery = 1, repair = 1,
				convoy = 1, lowPlayerRepair = 0.1 },
			hard = { pressure = 1.3, support = 0.75, income = 1.2, production = 1.2, delivery = 0.67, repair = 0.75,
				convoy = 0.8, lowPlayerRepair = 0 },
		},
		lowPlayerCount = 2,
		-- (The AI side's pressure can also grow over the campaign: that is the personality
		-- trait `echelons`, rc_personality, on for Deep Battle only.)
		-- Not counted as active players: transport aircraft (Foothold leaves such types
		-- out of its counts too).
		ignoreTypes = { ["C-130J-30"] = true, ["Hercules"] = true, ["C-130"] = true, ["An-26B"] = true,
			["An-30M"] = true, ["IL-76MD"] = true, ["C-17A"] = true, ["Yak-52"] = true, ["CH-47Fbl1"] = true,
			["Mi-26"] = true },
	},

	-- Theater commander (plan section 8.2). Plans at the start and replans as things change.
	commander = {
		enabled = true,
		maxPackagesPerSide = 40, -- hard cap on one planning pass
		-- Bases that get a BARCAP: the fleet, and this many of the threatened land
		-- bases nearest the enemy (Retribution plans one over every threatened base).
		maxBarcapBases = 3,
		-- Retribution randomises red's airbase threat range only (notes D10).
		randomThreatRange = { blue = false, red = true },
		strikeIadsBuildings = false, -- Retribution: only with the Skynet plugin (notes D9)
		-- Replanning between turns (plan section 7 "top-up"): a side replans when
		-- something changed (a package ended, a target died, a base changed hands),
		-- at most every minReplanSeconds, and at least every topUpSeconds. A replan
		-- only ADDS packages; flying ones are never cancelled by it.
		replanCheckSeconds = 60,
		-- A replan is spread over several frames: this much planning per slice,
		-- one slice every sliceSeconds. (Needs os.clock; without it: one package per slice.)
		sliceBudgetMs = 8,
		sliceSeconds = 0.5,
		minReplanSeconds = 600,
		topUpSeconds = 900,
		-- Owner decision: carrier-based tankers (S-3B) fly recovery for their own
		-- ship only, never theater or package tanking; a carrier gets a recovery
		-- tanker once this many of its aircraft are out (Retribution: 8).
		-- "Human" planning: no two passes look at the map the same way.
		human = {
			enabled = true,
			jitter = 0.3, -- target distances are judged +-30 %
			skipChance = 0.15, -- chance to pass over an attack target this pass
			stanceJitter = 0.15, -- stance thresholds are judged +-15 % (rolled once per stance decision)
			focusRadius = 80000, -- targets this close to the main effort...
			focusBonus = 0.5, -- ...look this much nearer
		},
		-- Personality per side: "auto" (best fit for the faction, rc_personality), or one of
		-- "airland", "deep_battle", "preemptive", "umbrella", "fires", "retribution" (neutral).
		personality = { blue = "auto", red = "auto" },
		-- Replans start from what is already queued or flying: those targets, CAP
		-- stations and aircraft are taken as covered (Retribution turnless note).
		planAgainstActive = true,
		-- The main effort (idea from Foothold's director): the enemy front base with the
		-- best score (value, weakness, supply, SAM cover, history), a weighted pick among
		-- the top 3. Held at least minMinutes and at most maxHours of campaign time (x the
		-- personality's holdFactor); in between it changes only when another base scores
		-- switchRatio x higher (+ switchMargin) on `confirmations` passes in a row.
		mainEffort = { enabled = true, minMinutes = 45, maxHours = 3, switchRatio = 1.35, switchMargin = 10,
			confirmations = 2, history = 3 },
		-- Stances: a replan may raise a front's stance at any time; it lowers it only
		-- after the personality's hold time and on `confirmations` passes in a row, and
		-- only when the force ratio is below the held stance's threshold by more than the
		-- personality's margin. Below `collapse` x that threshold it drops at once. The
		-- free pass, every freePassMinutes (Retribution decides freely at every turn), decides freely.
		stances = { confirmations = 2, collapse = 0.6, freePassMinutes = 60 },
		-- A side that loses a base it still borders makes it its main effort at once,
		-- replans within replanSeconds, and for the personality's window its CAS/BAI there
		-- is not held back by SHAPE.
		counterattack = { enabled = true, replanSeconds = 60 },
		-- Defensive plan (Foothold): each side's most threatened own base (and a second)
		-- from enemy stance and momentum, own strength and supply, recent losses, value.
		-- It gets BARCAP, re-sited SAMs, convoys, repairs and reinforcements first.
		defensivePlan = { enabled = true, minMinutes = 5, threshold = 40, switchConfirmations = 2,
			lossHalfLife = 1800, procurement = true },
		-- Air posture: a side that lost more than its personality's share of aircraft in
		-- the last `windowMinutes` CONSERVEs (half the attack slots, no deep strikes); one
		-- with spare aircraft against a weakened enemy PRESSes (+pressureExtra slots).
		posture = { enabled = true, windowMinutes = 60, holdMinutes = { 8, 15 }, pressureExtra = 2 },
		-- After the first long run (115 aircraft lost in 4 h): no attack package is
		-- routed past a live SAM, and air defences are attacked nearest-first.
		-- Air operations in phases (idea from Foothold's director: roles are either
		-- "shape" or "assault"). While radar SAMs still cover the front or the main
		-- effort, only shaping flies: DEAD/SEAD, CAP, OCA. CAS, BAI, strikes and
		-- interdiction wait for ASSAULT. A side never shapes longer than maxShapeMinutes,
		-- and once in ASSAULT it stays there at least minAssaultMinutes.
		-- Each front has its own phase (0.3 pre 2): a radar SAM over one front no longer
		-- holds back assault roles on the others. Assault targets within areaRadius of a
		-- shaping front's line wait; maxShapeMinutes is x the personality's shapeFactor.
		phases = { enabled = true, maxShapeMinutes = 90, minAssaultMinutes = 30, focusRadius = 60000, areaRadius = 60000 },
		reserveShare = 0.25, -- of each squadron, kept out of attack packages
		-- Heavy bombers (owner 2026-11-30: "make sure they use large bombers when able";
		-- "make the usage of bombers behave differently with each personality"): these DCS
		-- types. How each side uses them is its personality's `bombers` trait
		-- (rc_personality: which tasks prefer them and by how much, how far into SAM cover
		-- a bomber raid goes, flight size, reserve, attack altitude). Retribution gives
		-- some a far too short mission range (Tu-22M3: 150 NM): on the tasks their
		-- personality prefers them for, they may fly at least minRangeNm.
		bombers = {
			types = { "B-52H", "B-1B", "Tu-160", "Tu-95MS", "Tu-142", "Tu-22M3", "H-6J" },
			minRangeNm = 1200,
		},
		-- Escort flights of each kind (SEAD, air-to-air, tanker) per package; 0 = as
		-- Retribution proposes (up to three SEAD-type flights on one DEAD package).
		escortsPerKind = 1,
		avoidLiveSams = true,
		iadsRollback = true,
		carrierTankersRecoveryOnly = true,
		recoveryMinAircraft = 2,
		-- Player pressure (idea from Foothold's reactive red): every checkSeconds, each
		-- enemy player in the air adds 3, 2 and 1 to the three own bases nearest him
		-- within rangeNm. That total x defenseWeight (at most 60) is a threat in the
		-- defensive plan. A base at capAt or more, with enemy fighters among it, gets one
		-- more BARCAP round for holdMinutes; then cooldownMinutes before the next.
		pressure = { enabled = true, checkSeconds = 120, rangeNm = 90, defenseWeight = 5, capAt = 10,
			holdMinutes = 25, cooldownMinutes = 25 },
		-- Loss memory (idea from Foothold's battlefield intelligence), saved: aircraft
		-- lost per target area (the base the target belongs to) and cause (enemy
		-- aircraft or ground fire), and convoy trucks lost per road. It fades with
		-- halfLifeMinutes and is forgotten after forgetHours without news. A package
		-- into an area that cost escortAt aircraft per sortie (at least minSorties
		-- counted) gets a fighter or SEAD escort even where Retribution's threat circles
		-- want none; such an escort is optional (missing, the package still flies). The
		-- share of trucks lost on the worst road into a base x convoyWeight is a threat
		-- in the defensive plan.
		memory = { enabled = true, halfLifeMinutes = 45, forgetHours = 3, escortAt = 0.34, minSorties = 3,
			convoyWeight = 40 },
		-- Hunters (idea from Foothold): an enemy player with groundKills ground or airKills
		-- air kills in one life has, at each further kill, `chance` of a pair of fighters
		-- sent after him (MOOSE intercept) from the nearest BARCAP/interceptor squadron
		-- between minNm and maxNm away. One hunt per life, cooldownMinutes between hunts.
		-- Helicopter pilots are not hunted. notify = false: the hunted player is not told
		-- (owner: no warning; more kills before a hunt, and a lower chance).
		hunter = { enabled = true, groundKills = 15, airKills = 6, chance = 0.1, flight = 2,
			minNm = 30, maxNm = 200, cooldownMinutes = 30, notify = false },
		-- CAP on demand (owner, after every campaign opened with a CAP rush and a jam at
		-- one airfield; ideas from Foothold's CAP slots and reactive CAP). While no enemy
		-- aircraft is within threatNm of its bases, a side keeps `standing` CAP stations,
		-- the first firstMinutes (random, per side) after each mission start. A base with
		-- enemy aircraft near (AI flights that are not support or transport, players not
		-- in helicopters) or under player pressure gets CAP as before, within
		-- air.maxCapPackagesPerSide. With escortOnThreat the fighters of an AEW&C or
		-- tanker package wait on the ground until enemy fighters come within
		-- escortThreatNm of its station. spreadNm: each flight already planned from a
		-- base in a pass makes that base look this much farther (flights spread out).
		-- onDemand = false: Retribution's CAP, as before.
		-- reserveAircraft: while no CAP is queued or up, this much of air.maxAircraftPerSide
		-- stays free for it (the opening strikes would otherwise take it all), at most half
		-- the budget (dcs.log 2026-11-29: the front's and the carrier's CAPs kept all 8
		-- aircraft of the 0-player stage, and no strike left in the first 20 minutes).
		-- Retribution's PlanAirAssault: a side lands helicopter-borne troops on an enemy
		-- or neutral base next to one of its own with no defender left (at most perPass
		-- per planning pass, one per target every cooldownMinutes; rc_air airlift).
		airAssault = { enabled = true, perPass = 1, cooldownMinutes = 45 },
		-- Retribution's AttackMotorpools: BAI (else STRIKE) on the enemy's motorpools.
		motorpools = true,
		-- fleetStanding: a carrier or LHA also keeps one standing CAP of its own.
		cap = { onDemand = true, standing = 1, firstMinutes = { 10, 25 }, threatNm = 60, checkSeconds = 60,
			escortOnThreat = true, escortThreatNm = 100, spreadNm = 40, reserveAircraft = 4, fleetStanding = true,
			-- planWithinLimit: no more CAPs are planned than may still launch
			-- (air.maxCapPackagesPerSide, the balance stages). With many players near, the
			-- commander planned one over each of nine bases, and those it could not launch
			-- took the fighters and the plan's time from every attack.
			planWithinLimit = true },
	},

	-- Air war executor (plan section 8.3): MOOSE AIRWING / SQUADRON / AUFTRAG.
	air = {
		enabled = true,
		grouping = 2, -- aircraft per MOOSE asset group (AEW&C, tankers: 1)
		takeoff = "hot", -- "hot", "cold" or "air"
		-- FOBs: helicopters start on the pads, engines running (owner, once each FOB's
		-- pads were one FARP group with a spot per pad; with one heliport per pad they
		-- had to start in the air, "air"). A pad MOOSE finds full still falls under
		-- padStuckSeconds (the flight is cancelled and the pad rests).
		fobTakeoff = "hot",
		tickSeconds = 30,
		firstLaunchDelay = 120, -- seconds after planning before the first package
		packageTimeout = 3 * 3600, -- a package still flying after this is cancelled
		-- AbortNonViableMissions (plan 11): a queued package is checked this often and
		-- cancelled if its base ran out of fuel or a live SAM now covers its way in.
		abortCheckSeconds = 60,
		homeboundSeconds = 4 * 3600, -- a flight whose mission is over keeps its squadron (losses count) until it is gone, or this long
		logFlightEnds = true, -- one log line when a flight is low on fuel, out of ammo, its mission ends or it turns back
		maxActivePackagesPerSide = 8, -- hard cap on packages in the air or waiting
		maxSupportPackagesPerSide = 4, -- of those: CAP, AEW&C and tankers (the rest stays free for attacks)
		-- CAP of its own. First long DCS run: red, with five fighter squadrons and
		-- every base inside the enemy's threat range, kept four CAP flights up and
		-- replaced each one the moment it was shot down: 14 to 20 CAP sorties an hour.
		maxCapPackagesPerSide = 2, -- CAP packages in the air or waiting, per side
		-- Owner, after the pre2 run (lag, crowded sky): every campaign AI aircraft of a
		-- side that is queued or in the air (package flights, helicopters, transports)
		-- counts against this. A package that does not fit waits. CONSERVE posture: x0.6,
		-- PRESSURE: +4. 0 = no limit.
		-- Share of the AI aircraft allowed while the server is late (frontfocus.budget:
		-- tight = over lowerMs a frame, slow = over slowMs).
		loadShare = { tight = 1, slow = 0.75 },
		-- And by the time it has to spare (FF.airRoom, shared by both sides as their aircraft
		-- caps are, so the side against many players gets more): new combat flights only into
		-- that room, but always up to minPerSide aircraft over 20 fps; with none left, one
		-- helicopter or transport flight of a kind per side. At the hard limit nothing. pendingSeconds: how long after its
		-- launch a flight still counts as to come (its cost shows once it is over the front).
		-- minShare: minPerSide grows with the side's aircraft cap, so with the players (10
		-- against 12 players). fit: a package is cut to the room there is, a pair at least,
		-- in place of a big one that waits.
		loadRoom = { enabled = true, minPerSide = 4, minShare = 0.25, pendingSeconds = 300, fit = true },
		maxAircraftPerSide = 24,
		-- Ramp starts (rc_air, owner 2026-11-29 "hybrid: next flight only"): a queued attack
		-- package's flights from an airfield stand cold and uncontrolled on the ramp
		-- leadMinutes before launch (bombable, real aircraft), then start up for their
		-- mission. At most maxGroupsPerSide such groups per side at a time (performance:
		-- each is a full AI group), and only where keepFreeSpots parking spots stay free
		-- for players. enabled = false: every flight spawns at launch through its airwing.
		rampStart = { enabled = true, leadMinutes = 12, maxGroupsPerSide = 2, keepFreeSpots = 4 },
		-- (maxAircraftPerSide and the balance stages' `aircraft` count combat packages only:
		-- CAP and attacks. AEW&C and tankers have the support slots, helicopter CAS, troop
		-- lifts and supply flights their own flight caps. dcs.log 2026-11-29.)
		capRestMinutes = 20, -- a station whose CAP ended early is left empty this long
		launchSpacing = 180, -- at most one package launch per side in this many seconds
		-- Real escorts (owner, after the Syria North run). An attack package's fighter
		-- escort takes off once its first flight is up and follows it (MOOSE ESCORT,
		-- engaging aircraft within engageNm). Attack flights fly through an ingress
		-- point ingressNm before the target; within handoverNm of it the escort stops
		-- following and holds a CAP there for holdMinutes (racetrack holdLegNm), covering
		-- the way in and out. An escort whose flight is not up after waitSeconds stays home.
		escorts = { enabled = true, ingressNm = 20, handoverNm = 3, engageNm = 25, holdMinutes = 20, holdLegNm = 10,
			waitSeconds = 1200 },
		-- Takeoffs per airfield (owner, after the opening traffic jams): flights from one
		-- airfield or ship start at least this many seconds apart per asset group
		-- (MOOSE AUFTRAG:SetTime). Helicopters and air starts are not spaced. 0 = off.
		takeoffGap = 120,
		-- A finished mission leaves its MOOSE airwing's queue this long after it is over
		-- (MOOSE keeps them otherwise, and the queues grow all session).
		retireSeconds = 60,
		-- FOB pads: a flight MOOSE has still not started this long after its start time
		-- (no free spot on its pad) is cancelled, and that pad takes no new flight for
		-- padRestSeconds. 0 = off.
		padStuckSeconds = 300,
		padRestSeconds = 900,
		-- Air starts near players (docs/research/sam-culling-fps.md P5): a flight from an
		-- airfield with a player within radiusNm starts in the air above it instead of
		-- taxiing (the squadron's assets in stock change takeoff type until no player is
		-- near at a later launch). Off by default: to try in DCS.
		airStartNearPlayers = { enabled = false, radiusNm = 10 },
		capRadius = 46000, -- CAP engages aircraft only this close to its station (m, about 25 NM)
		-- Speeds. MOOSE's defaults are 350 KIAS on CAP (about 550 knots true at
		-- altitude) and up to 380 knots to the target; these are calmer.
		capSpeedKias = 250, -- on the racetrack (indicated; MOOSE corrects for altitude)
		cruiseKnots = 330, -- to and from the target for every other mission
		capAltitudeFt = { 18000, 28000 }, -- CAP stations inside this band
		-- Rules of engagement: 2 = "open fire" (only what the mission names: the
		-- assigned target, or aircraft inside the CAP zone). 1 or 0 lets every
		-- flight chase anything it detects, across the whole map.
		roe = 2,
		-- Against a radar SAM that reaches at least this far, the DEAD flight itself
		-- carries anti-radiation missiles if its squadron has such a loadout, and
		-- flights without them start this many seconds after the ones with them.
		armStandoffRange = 15000,
		strikerDelay = 300,
		-- Anti-radiation flights start their attack this far from the site (MOOSE's
		-- default is 20 % of the way there, where a radar that MANTIS keeps dark
		-- cannot be attacked, so the flight went home), and on the way in they may
		-- engage air defences this close to the site.
		seadIngress = 45000,
		seadEngageRadius = 35000,
		awacsAltitudeFt = 30000,
		-- Mission start: packages that are due together (CAP, AEW&C, tankers) are
		-- launched one at a time, this many seconds apart per side, for this long.
		openingSpacing = 420,
		openingSeconds = 2400,
		-- CAP patrols a racetrack along the drawn front, this far on the own side of
		-- it; only without a front nearby does it fall back to a station off its base.
		capBehindFront = { 20000, 45000 },
		capFrontMax = 300000, -- a front farther than this from the base is "not nearby"
		-- Airlift: transport helicopters land troops at the front and supplies at
		-- bases; transport planes drop supplies from an orbit over the base.
		maxExtraFlightsPerSide = 2, -- helicopter CAS and troop lifts in the air at once (was 4)
		maxSupplyFlightsPerSide = 2, -- supply flights in the air at once (was 1; long hauls are flown now), apart from those
		-- Each kind of lift (troops, supplies) has its own cooldown per side.
		airlift = { enabled = true, heliTons = 4, planeTons = 40, troopRange = 280000, cooldown = 900,
			-- Helicopters land beside an airfield, never on its runways or taxiways (owner):
			-- the landing point moves to open ground at least runwayClear m from every
			-- runway (Airbase:getRunways) and off runway/taxiway surface, searched in rings
			-- out to searchRadius m from the base.
			runwayClear = 150, searchRadius = 900,
			-- After the drop a helicopter is taken out of DCS where it landed and its
			-- airframe goes back to its squadron (MOOSE OPSGROUP:ReturnToLegion), instead
			-- of flying home (owner). Landed, or despawnSeconds after it arrived.
			despawnHelicopters = true, despawnSeconds = 240,
			-- Supply flights (owner, 2026-12-29: "supply helicopters or planes should sit on the
			-- ground for 3 minutes before despawning and adding supplies to the zone", "dont have
			-- planes resupply farps or fobs"): they land and stand groundSeconds; then the load
			-- counts and the aircraft goes. Planes land at airfields only (landWithin m of the
			-- field's centre counts), turning in to land planeTurnIn m out. A helicopter over
			-- ground DCS will not land it on unloads after hoverSeconds near its place.
			groundSeconds = 180, landWithin = 6000, planeTurnIn = 60000, hoverSeconds = 600 },
		-- Squadrons move up (owner): every checkSeconds, per side, up to maxMoves idle
		-- squadrons move to an own base at least minGain closer to the enemy that their
		-- aircraft can use and that has parking room. Planes never move to a base on an
		-- active front; attack helicopters may. Tankers, AEW&C and transports stay put.
		-- A squadron that moved stays at least holdSeconds. The aircraft are not flown
		-- over: they appear at the new base.
		basing = { enabled = true, checkSeconds = 1800, firstCheck = 900, maxMoves = 1, minGain = 40000, holdSeconds = 7200 },
		-- Attack helicopters fly CAS over a front on their own schedule (they are
		-- too short-legged and too slow to be picked by the package planner).
		heliCas = { enabled = true, range = 260000, flight = 2, cooldown = 1200, duration = 1500 },
		-- Tanker and AEW&C stations (rc_air.supportStation): in own territory, both
		-- ends of the racetrack clear of live enemy radar SAMs (range + samMargin),
		-- of enemy bases (baseStandoff) and of the front line (frontStandoff).
		support = {
			enabled = true,
			tanker = { frontStandoff = 50000, baseStandoff = 60000, samMargin = 20000, legNm = 30 },
			-- maxFrontNm: the forward AEW&C (the one from the base nearest the enemy) keeps
			-- both racetrack ends within this of the front, and always has an escort.
			awacs = { frontStandoff = 80000, baseStandoff = 90000, samMargin = 30000, legNm = 40, maxFrontNm = 100 },
			searchRadius = 300000, searchStep = 10000, searchBearings = 16,
			theaterMargin = 80000, -- how far outside the box around all bases a station may be
			-- A station under a friendly SAM of at least coverMinRange (its racetrack's
			-- middle within coverShare of that range) wins over a nearer one up to
			-- coverBonus metres closer; it needs no HAVCAP.
			coverMinRange = 25000, coverShare = 0.8, coverBonus = 40000,
			havcapAhead = 25000, -- HAVCAP racetrack this far from the station toward the threat
			cacheSeconds = 900,
		},
		capStationDistance = { 25000, 70000 }, -- station distance from the base, toward the threat
		capBearingSpread = 50, -- degrees either side of the threat bearing
		capLegNm = { 25, 45 }, -- racetrack length
		seadRadius = 40000,
		casRadius = 12000, -- CAS zone around the front position (m)
	},

	iads = {
		enabled = true,
		-- Comms, power stations and command centres of Retribution's advanced IADS:
		-- a site without power goes dark, one without comms (or whose side has lost
		-- its command centres) leaves the network and fights on its own.
		nodes = { enabled = true, checkSeconds = 30 },
	},

	-- Culling (plan section 14, the spawn bubble). An objective (SAM site, EWR, base
	-- defence group, building) exists in DCS only while something is near it: a
	-- front, a campaign aircraft, a player, or a package that targets it. Otherwise
	-- it is a record in the state: it cannot be seen or hit, and costs nothing.
	-- Ships and carriers are never culled.
	cull = {
		enabled = true,
		rangeNm = 120, -- around every front (owner: about 120 NM)
		minRangeNm = 45, -- the range shrinks to this first
		-- Over the unit cap (frontfocus.budget) by more than that: the other objectives'
		-- range to lowRangeNm, then the air defence sites' own range round the fronts to
		-- adMinRangeNm (they used to keep all of rangeNm, so a cap of 200 and one of
		-- 1500 left the same units live). Near a player nothing changes.
		lowRangeNm = 25,
		adMinRangeNm = 25,
		-- What is in DCS is not taken out to spare the server (owner, 2026-12-28: no despawning
		-- of units once they are spawned): the unit cap counts at the start and for what comes
		-- later. Only what nobody is near any more still goes, after lingerSeconds. false: ranges
		-- shrink over the cap, and slowSteps and slowLingerSeconds count.
		keepSpawned = true,
		slowSteps = 4, -- range steps per check while the server is slow (else 1)
		slowLingerSeconds = 60, -- and lingerSeconds then
		-- Only players bring things back beyond the front range (owner decision). AI
		-- flights wake nothing, and the commander's packages are not sent against
		-- a target that is culled.
		aircraftRangeNm = 70, -- enemy early-warning radars this close to a player are live
		samMarginNm = 22, -- enemy SAM sites: their own reach plus this, around a player
		playerRangeNm = 40, -- everything this close to a player is live (what he can see)
		-- Wake lead: each player also counts where he will be this many seconds ahead
		-- (his velocity), for the enemy SAM and EWR sites only, so a fast jet does not
		-- outrun a check. 0 = off.
		leadSeconds = 120,
		-- Levels of detail for SAM and EWR sites (docs/research/sam-culling-fps.md). Around
		-- a player in the air only the groups that can reach him spawn (each group's own
		-- reach + samMarginNm): an S-300 site 80 NM away is its S-300 group. The full site
		-- (its logistics trucks, a DCS group of their own named RC|LOG|..., the point
		-- defence, the dressing kit and the guards) within playerRangeNm of a player or
		-- at a front. Over maxLiveUnits, the extras of front sites away from players go
		-- first, before the front range shrinks.
		-- trucksAiOff: Controller:setOnOff(false) on the truck groups (they stand still
		-- and never fight). Off by default: to try in DCS.
		lod = { enabled = true, trucksAiOff = false },
		-- Dynamic: while more campaign units than this would be live, the front range
		-- shrinks by `step` per check; it grows back when there is room again.
		maxLiveUnits = 650,
		step = 0.92,
		checkSeconds = 60,
		hysteresis = 1.12, -- removed only beyond range x this...
		lingerSeconds = 420, -- ...and after being out of range this long
		removePerCheck = 12, -- objectives removed per check at most
	},

	-- Front focus (rc_frontfocus; owner 2026-12-01). Every front stays in DCS. A QUIET
	-- front (no player within hotNm of its line or groups) is a thin line, the same on
	-- both sides: thinGroups line groups of up to thinUnits a side, plus its battery;
	-- never empty while the base has line vehicles. A HOT front fills from the unit
	-- budget below, the same caps for both sides (players tip the fight), with
	-- reinforcements hotReinforceFactor times as often, driving up from the base or the
	-- forward motorpool into the emptiest places of the line. Nothing spawns within
	-- hideNm of a player (it waits; a reinforcement drives up instead), and a group sent
	-- home leaves DCS at its base only while no player is within hideNm.
	-- Cooling: coolSeconds after nobody was within coolNm, line groups over thinGroups
	-- (+ the momentum surge) drive home, one per side per check, the outermost first.
	-- Spreading: a fuller line is wider (ground.groupSpacing per slot); two front lines
	-- within joinNm of each other, side by side, join into one wide line (each spreads to
	-- the midpoint; a player near one heats both).
	-- Flanking: on a hot front with an attacking stance and at least flank.minGroups
	-- line groups, the outermost group at each end swings out (swingBack metres short of
	-- the enemy line, outset metres past its end) and turns in on the enemy's flank,
	-- stopping `short` metres short of level with the enemy's outermost group.
	frontfocus = {
		enabled = true,
		hotNm = 40, -- a player this close to the line or one of its groups: the front is hot
		coolNm = 55, -- ...and it is quiet again when nobody is within this...
		coolSeconds = 300, -- ...for this long
		leadSeconds = 120, -- a flying player also counts where they will be this many seconds ahead
		checkSeconds = 60, -- a front wakes or sleeps up to this long after a player comes or goes (was 30; owner, 2026-12-02)
		thinGroups = 2,
		thinUnits = 4,
		hotReinforceFactor = 0.35, -- x ground.reinforceSeconds on a hot front
		evenMargin = 2, -- on a hot front neither side has more than this many line groups over the other
		hideNm = 6,
		joinNm = 15,
		maxGap = 900, -- m between neighbours in a line at most: a line is no wider than its groups fill (nil: as wide as its caps and joined fronts ask)
		spreadSeconds = 180, -- a line moves sideways into its spread places at most this often
		flank = { enabled = true, minGroups = 6, outset = 1200, short = 200, swingBack = 2500, rerouteMeters = 700,
			-- The ends of the enemy line: only groups within lineDepth m of it and lineWidth m to
			-- either side (not one still far back on its road); no way round longer than maxDrive m.
			lineDepth = 4000, lineWidth = 10000, maxDrive = 12000 },
		-- Air defence sites around a quiet front are at their core: their fighting groups
		-- stay for the AI air war, their trucks, dressing and guards do not.
		coreSitesAtQuietFronts = true,
		-- nil: objectives around a quiet front are culled as around a hot one
		-- (cull.rangeNm), so the AI air war keeps its targets. A number (NM) culls them
		-- closer: fewer live units, but the commander's packages are not sent against
		-- culled targets.
		objectiveRangeNm = nil,
		logMinutes = 30, -- a "frontfocus:" summary line
		-- The main front (owner 2026-12-02: "the fronts are very thin at the start and
		-- units die right after spawn, choose one front to be the main one at the start
		-- and give 1/3 the unit cap then let it spread out with the built system").
		-- One front is hot from the start, players or not, and its two sides share
		-- `share` of the unit budget below (half each), up to maxGroupsPerSide line
		-- groups a side of up to maxUnitsPerGroup (owner, for performance: "the main
		-- frontline has a few less groups"; 24 groups of up to 6 before). Its line is deployed and
		-- refilled from that (as far as the bases have the vehicles), not only from the
		-- base's front-line capacity, and at a deploy it spawns startBack metres farther
		-- back than its places and drives up into them (no line appears inside the
		-- other's guns). The other fronts start thin as before; fronts near players heat
		-- and share what is left of the budget. The main front stays hot for holdMinutes
		-- after the start (owner, asked whether it should keep its third all mission:
		-- "let it cool down"), then like any front: quiet when no player is near, its
		-- extra groups drive home; a player near heats it again with its share. Its share
		-- comes out of the budget like the rest (nothing goes over budget.liveUnits).
		-- Which front: `bases` names it ({ "Kutaisi", "Senaki-Kolkhi" }, or one base for
		-- that base's strongest front); nil picks the front where the weaker side has the
		-- most line vehicles (a fight both sides can feed). The pick is saved and kept
		-- over restarts; when its front is gone (a capture) a new one is picked
		-- (reselect = false: no main front after that). enabled = false: as before.
		mainFront = {
			enabled = true,
			share = 1 / 3,
			maxGroupsPerSide = 18, -- (was 24; owner, 2026-12-02)
			maxUnitsPerGroup = 4, -- (nil: budget.liveMaxUnitsPerGroup, 6; 4 keeps fewer groups from growing back into bigger ones)
			startBack = 1500,
			holdMinutes = 30,
			bases = nil,
			reselect = true,
		},
		-- The unit budget (owner: "fill them to max performance capacity"; 700 to 1200,
		-- "prioritizing sam's then the frontlines then objectives", 2026-12-02): live
		-- campaign ground units, filled in that order. Air defence sites (SAMs and their
		-- radars, kept to the full cull.rangeNm) and the ground groups off the hot fronts
		-- come first; the hot fronts' sides share what they leave; the other objectives
		-- (ships and buildings, never culled, among them) get what is left after that (the
		-- culling range shrinks for them, never under cull.minRangeNm). On the hot fronts: line groups of
		-- ground.maxUnitsPerGroup first, then bigger groups,
		-- never under ground.maxGroupsPerSidePerFront x maxUnitsPerGroup and never over
		-- liveMaxGroupsPerSide x liveMaxUnitsPerGroup. Retribution's group sizes for the
		-- stance and the base's deployable share still apply.
		-- Adaptive (rc_frontfocus FF.judge): the cap follows the server's frame time, read
		-- from DCS's real clock (FF.realTime; no hook, no files, no server edits). It starts at
		-- liveUnits and climbs by raiseUnits every adjustSeconds to maxUnits while a frame
		-- takes raiseMs or less and the cap is nearly used. Over lowerMs (33 fps) it goes
		-- down a step, over slowMs (25 fps) two, over 1.7 x slowMs three, from what is
		-- live, to minUnits at least. A raise that made frames raiseFeltMs longer is taken
		-- back, and a cap the server could not carry is not tried again for
		-- ceilingMinutes. While the server is slow, AI flights and reinforcements hold
		-- back too. The cap counts vehicles and ships, not buildings.
		-- A shrinking budget sends no groups away: the fronts just get no more.
		-- enabled = false: hot fronts at the fixed caps.
		budget = {
			enabled = true,
			liveUnits = 500, -- the start of every mission (owner, 2026-12-23: "start at 500 and go to 1000")
			minUnits = 300,
			maxUnits = 1000,
			liveMaxGroupsPerSide = 12,
			liveMaxUnitsPerGroup = 6,
			adaptive = true,
			raiseMs = 20, -- frame times, ms
			-- Owner, 2026-12-28: "15fps is the hard lower limit and dcs server can only go up to
			-- 62fps", and more AI aircraft instead. The readings are 1 to 2 fps above DKS-Telemetry's.
			lowerMs = 50, -- 20 fps: the cap goes down (which takes nothing away: cull.keepSpawned)
			slowMs = 57, -- 17.5 fps: reinforcements come half as often
			hardMs = 62, -- 16 fps here, 15 in telemetry: no new AI flights or reinforcements
			cappedMs = 17.5, -- shorter frames wait for the server's own limit of 62 fps
			raiseUnits = 50,
			raiseFeltMs = 4,
			adjustSeconds = 120, -- between raises
			lowerSeconds = 180, -- between cuts (the culling needs a minute or two to act on one)
			slowSeconds = 75, -- the same while the server is slow
			ceilingMinutes = 20,
			step = 0.1,
			-- Before it is slow: easeSeconds of readings at easeMs or more (25 fps) cut easeStep
			-- of what is live, down to liveUnits at most (owner's log 2026-12-23: ten minutes at
			-- 34 to 43 fps with the cap still at 800, then 13 fps).
			easeMs = 40, easeSeconds = 60, easeStep = 0.05,
			-- The fps readings (FF.watchFrames), from settleSeconds into the mission on (the start's
			-- spawning and road searches freeze DCS): a look at the real clock every
			-- lookSeconds and a chain of looks every chainSeconds, read every everySeconds over the
			-- last windowSeconds. evenShare: how many frames have to be about as long as the middle
			-- one, or the gaps are not the ends of frames. No raise from fullPace on, tight from
			-- noReservePace on (the share of a frame that simulating takes).
			settleSeconds = 90,
			lookSeconds = 0.25, chainSeconds = 2.5, evenShare = 0.75, everySeconds = 15, windowSeconds = 30, minChains = 4,
			fullPace = 0.6, noReservePace = 0.8, pauseSeconds = 10,
			-- New AI flights go up only while the server has time for them (FF.airRoom): an
			-- aircraft in the air takes about loadPerAircraft of its time (LAG_TEST_3 and 4, 700
			-- ground units: 0.01 to 0.03), and fillMs a frame is what it may fill up to when the
			-- fronts fight as hard as in the last peakSeconds (without the peakShare highest
			-- readings). startReserve: kept for the fronts until they fight, down to 0 at startMinutes.
			-- Tried on the load recorded in LAG_TEST_4: 15 to 21 aircraft on average instead of 13.
			-- loadPerWatch: that share is this x the ground units awake, loadPerAircraft at most.
			-- (27 readings of the owner's server, the two hour playtest of 2026-12-30 and
			-- LAG_TEST_3, fit it to 4 %: 0.014 an aircraft with 280 awake. With the fixed 0.03
			-- half the aircraft the server could carry stayed at home.) fillMs 50 in place of 60
			-- keeps the low points over 15 fps with them.
			loadPerWatch = 0.00005,
			loadPerAircraft = 0.03, fillMs = 50, peakSeconds = 600, peakShare = 0.2,
			startReserve = 0.15, startMinutes = 15,
			logSeconds = 300, -- the fps in the log
		},
	},


	-- Ground units with nothing to do switch their AI off (rc_rest; LAG_TEST_3 on the owner's
	-- server, 2026-12-28: every ground unit watching every aircraft is what costs most).
	rest = {
		enabled = true,
		checkSeconds = 10, -- aircraft are read this often
		groundSeconds = 30, -- and the ground groups this often
		groundKm = 10, -- an enemy ground group this close keeps them awake
		playerKm = 10, -- so does an enemy player's aircraft (10 and 8 km in place of 15 and 15: with 12 players over the map 30 units fewer awake)
		airMarginKm = 8, -- anti-aircraft guns: any enemy aircraft within their reach and this
		trucks = true, -- the trucks of the sites rest too (about 70 on The Ramtha Line): they never fight
		maxReachKm = 15, -- sites that reach farther never rest
		guardReachKm = 12, -- the reach taken for the guards of depots and the like
		lingerSeconds = 120, -- awake this long after the last reason
		hitSeconds = 600, -- and after a hit
		perCheck = 10, -- groups put to rest per check at most (waking is never held back)
	},

	-- Air defences look after themselves (plan section 11, PositionAirDefenses).
	defense = {
		enabled = true,
		checkSeconds = 300,
		repair = {
			enabled = true,
			quietSeconds = 1800, -- a site is repaired only this long after its last loss
			unitsPerCycle = 2, -- vehicles a side gets back per check, at most
			unitsPerHour = 4, -- repair capacity a side builds up
			maxCredit = 4, -- ...and the most it can save
			costPerUnit = 6, -- budget per vehicle, taken if the side has it
			minSupply = 0.25, -- supply level its base needs (below the 30 % floor a connected base keeps)
			-- Repairs by convoy (owner): a damaged site with more than minAlive of its
			-- vehicles alive is mended by a convoy of 4 trucks (ground.min/maxConvoyTrucks)
			-- from its base, carrying supplyTons from the base's stock. On arrival (within
			-- arriveRadius m) the dead vehicles come back and the convoy drives home; if the
			-- site is lost on the way it turns back and brings the supplies home. Sites at
			-- or below minAlive are not repaired. Without convoys (ground.convoys false)
			-- repairs stay instant, as before. Not kept over a restart.
			byConvoy = true, minAlive = 0.4, maxConvoysPerSide = 2, supplyTons = 30,
			arriveRadius = 700, timeoutSeconds = 5400,
		},
		resite = {
			enabled = true,
			forward = true, -- move rear sites to fronts and bare bases
			speed = 9, -- m/s
			scootWindow = 900, -- a hit within this many seconds makes a mobile site move
			scootDistance = { 1500, 3500 },
			behindFront = { 9000, 16000 }, -- where a site stands behind a front (m)
			coverRadius = 18000, -- "covered" = a live site this close
			maxDistance = 150000, -- a site drives at most this far
			maxMoving = 2, -- sites on the move per side
			arriveRadius = 600,
			timeout = 4 * 3600,
			-- Vehicles that can drive off and fight again; a site moves only if every
			-- living vehicle in it matches one of these.
			mobileTypes = { "Tor ", "Osa ", "Tunguska", "Strela", "Avenger", "Linebacker", "Shilka", "Gepard",
				"Vulcan", "Chaparral", "Roland", "Kub ", "SA-11 Buk", "Ural-375", "UAZ-469", "M 818", "HEMTT",
				"Tigr", "HQ-7", "SA-8", "SA-15", "SA-19" },
		},
	},

	-- Carriers and LHAs steam a long leg into the wind, then back.
	-- Long-range missile sites (Scud-B and the like; rc_missiles). Owner: used
	-- sparingly, so they cause no lag: per side at most one salvo every
	-- intervalSeconds (+- jitter share), from one site at one enemy building (else an
	-- airfield) between minRange and the launcher's range.
	missiles = {
		enabled = true,
		intervalSeconds = 2700, jitter = 0.25, firstDelaySeconds = 1200, checkSeconds = 60,
		salvo = 1, -- FireAtPoint expendQty (for the site's group)
		radius = 100, aimSpread = 150, -- m
		choice = 3, -- one of the best few targets, at random
		minRange = 30000, -- m
		ranges = { Scud_B = 290000, v1_launcher = 240000 }, -- m, by DCS type
		-- Other launchers (mods: Iskander, CJ-10, ATACMS, Shahed) by name, at defaultRange.
		patterns = { "Iskander", "SRBM", "GLCM", "CJ%-10", "ATACMS", "Shahed", "9K720" },
		defaultRange = 280000,
		ammoPerLaunch = 4, -- t from the site's base (rc_logistics)
		pinSeconds = 900, wakeSeconds = 10, -- a woken site is kept spawned this long
	},
	-- Carriers and LHAs (rc_naval): a racetrack centred on the station. Recovery leg
	-- into the wind for recoveryMinutes at the speed that gives windOverDeckKts over the
	-- deck (minKts..maxKts), then back downwind at returnKts. Every track is deep water
	-- (not shallows) every sampleStep, `clearance` either side and around its ends.
	naval = {
		enabled = true,
		checkSeconds = 60,
		recoveryMinutes = 30, -- a recovery window (owner: "more reasonable recovery legs")
		windOverDeckKts = 27,
		minKts = 12, maxKts = 30,
		returnKts = 18,
		transitKts = 22, -- to a new station (LHA moved by map mark, or after a restart)
		stationRadius = 30000, -- farther than this from the station: sail back to it first
		escortSpeedFactor = 1.08, -- escorts are given this much more speed than the carrier
		arriveRadius = 1500,
		legTimeout = 3 * 3600,
		sampleStep = 500, -- deep water is checked this often along a track (m)
		clearance = 2000, -- deep water this far either side of a track and around its ends (m)
		-- "lha" / "tarawa" in a coalition F10 map mark moves the side's LHA station (owner).
		lhaMarks = { enabled = true, cooldownSeconds = 600, maxKm = 250 },
	},

	-- Cargo ships on Retribution's shipping lanes (rc_shipping; owner: "make a ship
	-- convoy work if the campaign has it"). A lane between two bases of one side carries
	-- fuel and ammunition to the end that needs it: one of the faction's cargo ships per
	-- tonsPerShip of load (up to maxShips), at `kts`; a ship sunk takes its share of the
	-- load. escortChance: one of the faction's warships with it (frigate, destroyer,
	-- cruiser: the smallest it has). militaryChance: a faction with a landing ship sends
	-- landing ships instead, escorted when it has a warship (owner 2026-11-29).
	shipping = {
		enabled = true,
		checkSeconds = 60,
		sendSeconds = 3600, -- per lane, between two departures (times the balance convoy factor)
		maxShips = 3, tonsPerShip = 250, kts = 12,
		escortChance = 0.5, militaryChance = 0.25,
		minTons = 80, -- the receiver must need at least this, and the sender spare it
		arriveRadius = 3000,
		stuckSeconds = 1800, -- no progress this long: the load goes back to the sender
		maxHours = 10,
		fallbackType = "Dry-cargo ship-1",
	},

	-- A base that changes hands (plan 8.6, 10, 11).
	capture = {
		stockShare = 0.25, -- share of the fuel and ammo the new owner finds intact
		garrisonShare = 0.4, -- share of the attacking base's vehicles that moves in
		-- The groups at a captured base go on to the next front, or fall back to theirs, if
		-- it is no farther than this; else they hold where they are (km; on foot).
		carryOnKm = 120, carryOnFootKm = 25,
		-- The map's airfields that are not in the campaign: neutral, and taken by landing
		-- CTLD troops or vehicles there (owner, 2026-12-29). No income and no AI squadrons;
		-- players get their slots there (missions converted since then) and it is a CTLD load zone.
		neutralAirfields = true,
		secureTimeout = 2 * 3600, -- without any delivery the base still opens after this
		-- The new fronts of a captured base start this share of the road out from it
		-- (0 = at the base's minimum distance, as Retribution places it by strength).
		newFrontShare = 0.5,
		squadrons = 2, -- idle squadrons that move to a newly opened airfield
		minGain = 40000, -- ...if it is at least this much closer to the enemy (m)
		-- (A newly taken airfield on an active front gets no planes: see air.basing.)
		-- The two settings below apply only to a mission converted with --aircraft limited.
		-- The default conversion makes airfield aircraft unlimited: players can fly any
		-- installed type, mods included, and the script never touches the DCS warehouse.
		playerAirframes = 24, -- airframes per type for players at each held airfield (0 = squadron stock only)
		-- true: every aircraft type DCS has is stocked, so a player can fly anything
		-- from any airfield his side holds. false: only the types his side's squadrons fly.
		playerAnyType = true,
	},

	players = { menus = true }, -- F10 "Campaign" menu for both coalitions

	-- Readable names for the AI groups the commanders send out (rc_names), so players
	-- see what each one is tasked with: "Blue Tanks - Sochi-Adler front #12",
	-- "Red CAP Kutaisi RCSQ007_AID-12". The commanders find their groups the same way
	-- either way. enabled = false: the old names (RC|F|<side>|<n>, RCSQ007_AID-12).
	--   ground / air  name that family (false: old names for it only)
	--   side          start with "Blue" / "Red"
	--   target        air: name the target ("Strike ALLIGATOR"); false: the task only
	--                 (a name tells anyone who can see the group where it is going)
	--   maxPlace      characters of a base, objective or target name at most
	--   maxLabel      characters of an air label at most (before "<squadron>_AID-<n>")
	names = { enabled = true, ground = true, air = true, side = true, target = true, maxPlace = 24, maxLabel = 40 },

	-- F10 map-mark commands (rc_marks): "tanker ...", "jtac ...", "help".
	marks = { enabled = true },

	-- Tankers and AEW&C players can find (rc_support; f10_qol_ideas.md idea 10).
	-- Each tanker squadron of a side gets the next A/A TACAN channel and UHF frequency
	-- (squadron order, so they stay the same across restarts); AEW&C a frequency.
	support = {
		enabled = true,
		tacan = { blue = 51, red = 61, band = "Y" },
		tankerMHz = { blue = 251.0, red = 261.0 },
		awacsMHz = { blue = 255.0, red = 265.0 },
		step = 0.5, -- MHz between squadrons
		announce = true, -- coalition message when a tanker or AEW&C is airborne
	},

	-- Tankers moved by F10 map mark (rc_support; idea 9). Owner D3: anywhere the
	-- player wants, no stand-off from the front or SAMs. Owner D4: the racetrack is
	-- drawn for the own coalition.
	tankerMarks = {
		enabled = true,
		who = "pilots", -- "pilots": a player in an aeroplane; "anyone": any coalition mark
		cooldownSeconds = 600, -- between two moves of one tanker station
		playerCooldownSeconds = 300, -- between two moves by one player
		pinHours = 6, -- the next AI tankers for that base use the player's station this long
		clearPinOnLoss = true, -- a tanker shot down on a player's station drops it
		defaultLegNm = 30,
		maxLegNm = 80,
		minRemainingSeconds = 1200, -- a moved tanker stays at least this long
		draw = true,
	},

	-- Support called by F10 map mark at any time (rc_shop, rc_support, rc_jtac; after
	-- Foothold's buy menu): free (owner: no budget), no menu step (owner). F10 Campaign >
	-- Support shows the status and the commands; "help" in a map mark lists them.
	shop = {
		enabled = true,
		cooldownSeconds = { smoke = 300, flare = 300, illum = 300, cruise = 1800 }, -- per side
		-- Foothold's dynamic Texaco / Arco, plus an IL-78M (the IL-76 tanker) for any
		-- faction: one of each per side, started in the air at the mark, independent of
		-- the commander's tankers; not kept across a restart.
		tanker = {
			enabled = true,
			il78 = true,
			prefer = { boom = { "KC-135", "KC_10_Extender" },
				drogue = { "KC135MPRS", "KC130", "KC130J", "IL-78M", "KC_10_Extender_D", "S-3B Tanker" } },
			tacan = { blue = { boom = 41, drogue = 42, il78 = 43 }, red = { boom = 71, drogue = 72, il78 = 73 } }, -- A/A, support.tacan.band
			morse = { blue = { boom = "TKB", drogue = "TKD", il78 = "TKI" }, red = { boom = "TRB", drogue = "TRD", il78 = "TRI" } },
			mhz = { blue = { boom = 241.0, drogue = 242.0, il78 = 243.0 }, red = { boom = 271.0, drogue = 272.0, il78 = 273.0 } },
			altitudeFt = { boom = 16000, drogue = 18000, il78 = 18000 }, -- Foothold's Texaco / Arco
			speedKts = { boom = 286, drogue = 286, il78 = 286 },
			altitudeOptions = { boom = { 14000, 15000, 16000, 17000, 18000, 19000, 20000 },
				drogue = { 16000, 17000, 18000, 19000, 20000, 21000, 22000 },
				il78 = { 16000, 17000, 18000, 19000, 20000, 21000, 22000 } },
			speedOptions = { boom = { 220, 286, 300, 320, 340 }, drogue = { 220, 286, 300, 320, 340 }, il78 = { 220, 286, 300, 320, 340 } },
			unlimitedFuel = true,
			invisible = false, immortal = false, -- Foothold makes them both; here they can be shot down
			lostCooldownSeconds = 900, -- after one is shot down
		},
		-- Idea 34: a pilot near a tanker of his side is told its TACAN, frequency, altitude.
		near = { enabled = true, radiusNm = 5, resetNm = 10, checkSeconds = 10 },
		-- Idea 32: one cruise missile at every enemy unit and building within targetRadiusM
		-- of a map mark, from a ship put out of sight on the nearest open sea (stock DCS
		-- ships that fire land-attack missiles: Arleigh Burke, Ticonderoga).
		cruise = {
			enabled = true,
			targetRadiusM = 5000, -- owner: every enemy within 5 km of the mark
			maxMissiles = 30, -- air defence first, then the nearest
			salvoSeconds = 4, -- one launch order every this many seconds
			aimRadiusM = 10,
			shipType = { blue = "USS_Arleigh_Burke_IIa", red = "USS_Arleigh_Burke_IIa" },
			minRangeKm = 30, maxRangeKm = 1000, searchStepKm = 20, searchBearings = 16,
			missileKts = 480, despawnSeconds = 900, hidden = true, -- the ship goes this long after the last launch
		},
		-- Idea 39: "smoke [colour]" in a coalition map mark.
		markSmoke = { enabled = true, defaultColor = 0, cooldownSeconds = 60 }, -- 0 green
		markers = {
			smoke = true, flare = true, illum = true,
			radiusM = 5000, -- "smoke enemy", "flare", "illum": enemy positions this close to the mark
			count = 3, -- units marked (Foothold: 3)
			flareBursts = 3, flareBurstSeconds = 5,
			illumHeight = 1000, illumPower = 700000, -- Foothold's
		},
	},

	-- JTACs players call in (rc_jtac; idea 2, Foothold's JTAC).
	jtac = {
		enabled = true,
		-- true: the side can call JTACs whatever its faction or era (owner 2026-12-02);
		-- "auto": only if its faction has a JTAC (Retribution has_jtac); false: none.
		sides = { blue = true, red = true },
		maxPerSide = 2, -- on station at once; a new one replaces the oldest (Foothold: 2)
		-- "drone": every JTAC of both sides is droneType, whatever the faction or era
		-- (owner 2026-12-02: "the same reaper drone"); "faction": the faction's own JTAC
		-- aircraft (Retribution jtac_unit), else a ground JTAC; "ground": a recon vehicle.
		kind = "drone",
		droneType = "MQ-9 Reaper", -- the DCS type name of the JTAC drone
		needPlayers = true, -- a called JTAC leaves...
		idleSeconds = 600, -- ...this long after the side's last player left
		-- A JTAC that is shot down does not come back by itself (owner 2026-12-02: "do not
		-- auto respawn it but keep the cooldown"): its slot stays shut this long, then a
		-- player calls the next one with a "jtac here" mark.
		lostCooldownSeconds = 900,
		checkSeconds = 15, -- target search, marks, deaths, cooldowns
		laseSeconds = 1, -- the spot follows a moving target this often
		killHoldSeconds = 5, -- "kill confirmed", the next target after this (Foothold)
		selectMax = 27, -- targets in the Select target menu (9 per page)
		drone = {
			altitudeFt = 21000, -- it orbits over the player's mark (owner: high, harder to shoot down)
			speedKias = 100, -- knots indicated (owner); flown as true airspeed for its altitude
			rangeM = 12000, -- lases what it sees within this ground distance
			altitudeByType = { ["Yak-52"] = 5000 },
		},
		ground = { rangeM = 6000 }, -- a ground JTAC stands at the mark
		codes = { 1688, 1687, 1686, 1685, 1588, 1511, 1113 }, -- default code per slot
		smokeColor = 3, -- default (Foothold: orange); 0 green, 1 red, 2 white, 3 orange, 4 blue
		smokeCooldown = 30, flareCooldown = 20,
		illumCooldown = 120, illumHeight = 650, illumPower = 1000000,
		-- Coalition-only F10 marks on the enemy groups the JTAC sees (owner D1). Off (owner:
		-- the fog of war shows them anyway); true puts them back.
		marks = false,
		markSeconds = 600, -- a mark goes this long after the last sighting
		maxMarks = 12, -- per JTAC (air defence first, then the nearest)
		markMoveMetres = 300, -- a group that moved this far gets its mark moved
		markRefreshSeconds = 60,
		callsigns = { blue = { "Axeman", "Darknight", "Warrior", "Pointer", "Eyeball" },
			red = { "Kobra", "Sokol", "Berkut", "Filin", "Strela" } },
	},

	-- Site dressing (rc_dress; docs/research/strike_target_layouts.md): berms, gates,
	-- guard posts, tents, nets and parked vehicles around strike targets, motorpools,
	-- FOBs and roadblocks. Neutral and unscored: kills, income and AI aim points do
	-- not change. Each site is fitted to the terrain once and saved.
	dress = {
		enabled = true,
		infrastructure = true, -- kits around Retribution's depots, factories, tanks...
		emplacements = true, -- motorpool / FOB layouts (their live trucks stand in the layout)
		checkpoints = true, -- roadblocks become checkpoints on the road
		staticVehicles = true, -- parked vehicles as static objects (no AI)
		maxStatics = 700, -- dressing objects at most, campaign-wide...
		reserveForSites = 200, -- ...of which the infrastructure kits leave this many to RC's own sites
		perTick = 12, -- objects spawned per tick after the world is up...
		tickSeconds = 0.5, -- ...every this many seconds
		roadSearch = 400, -- a site turns to a road this close (m)
		maxSlopeRigid = 0.05, -- buildings, containers, walls: they do not tilt
		maxSlopeSoft = 0.15, -- vehicles, sandbags, nets, crates
		avoidScenery = true, -- keep clear of map buildings (world.searchObjects)
		-- A motorpool this close to its front line spreads out (research: about 46 m
		-- between vehicles under threat) and drops its gate.
		dispersal = { within = 12000, factor = 4 },
		-- Helicopter pads beside a forward FOB (SINGLE_HELIPAD statics of the FOB's side;
		-- DCS lets no one use a neutral pad), this far to the side of the supply point (m).
		-- Owner 2026-11-30: the layout of his farpfobexample.miz, six single pads in two
		-- facing rows, as one FARP (a spot per pad); count 1-6 takes the first ones, 0: none.
		-- Never in a building or on water (each pad's footprint is checked for water and
		-- slope, and against nearby buildings at their real size; the layout moves as a
		-- whole up to 120 m to clear ground, or is left out). Trees: see rc_dress.
		fobPads = { count = 6, offset = 190, frequency = 127.5 },
		-- Retribution's FARP sites get pads of their own (owner): this many beside the site,
		-- on its rear side, offset m clear of its farthest building; the FOB pads' spacing,
		-- frequency, dynamic spawn and stock. count = 0: none.
		farpSitePads = { count = 6, offset = 60 },
		-- Those pads are FARPs with dynamic spawn (owner). A script cannot make a
		-- warehouse unlimited, so each is filled with fuelKg of every liquid and
		-- `weapons` of every weapon item at spawn: more than a mission uses.
		farpStock = { fuelKg = 500000, weapons = 10000 },
		-- ZELL launchers (owner 2026-12-26: "add zell launchers for the f104 and the f100
		-- to both the ctld farps and the spawned farps"). DCS's own zero-length launch
		-- objects: the F-100D's "Zell" and the F-104G's "F104 ZELL Platform" (pydcs
		-- statics.Heliport, category Heliports). Each is a one-aircraft heliport: players
		-- pick it in the dynamic-spawn slot list, take the aircraft with its booster (F-100D
		-- station 10 "ZELL Booster", F-104G station 8 "RS-B 202" rocket, from the rearm
		-- menu if the spawn loadout lacks it) and launch with the module's own ZELL
		-- procedure. AI cannot fly from them. Every runtime pad site (FARP site pads,
		-- forward FOB pads, CTLD-built FARPs) gets one of each `back` m behind its pads,
		-- `spacing` m apart, facing away from the pads (the rocket climb goes out over open
		-- ground, not over the helicopters), clear of buildings, water and slopes like the
		-- pads; the converter puts the same pair beside every FOB's pads in the .miz.
		-- sides: which coalitions' FARPs get them. launchers: drop one to leave it out.
		zell = {
			enabled = true,
			sides = { blue = true, red = true },
			back = 80, -- m behind the pad layout's centre
			spacing = 70, -- m between the launchers
			launchers = {
				{ type = "F104 ZELL Platform", shapeName = "F-104G_ZELL_PLATFORM", aircraft = "F-104G", label = "F-104 ZELL",
					booster = "RS-B 202 rocket on station 8" },
				{ type = "Zell", shapeName = "ZELL", aircraft = "F-100D", label = "F-100 ZELL",
					booster = "ZELL Booster on station 10" },
			},
			-- Warehouse items set at each launcher besides farpStock's weapon list. MOOSE's
			-- ENUMS.Storage has only the F-100D's booster, by its weapon name and its model
			-- name; the F-104G's is listed here the same two ways (CoreMods/aircraft/F-104/
			-- Weapons.lua; "ZELL_ROCKET_F104" is its loadout CLSID, not an item). A name DCS
			-- does not know is ignored.
			stockItems = { "weapons.containers.ZELL Booster", "weapons.containers.ZellRocket",
				"weapons.containers.F104_ZeLLRocket", "weapons.containers.F-104_ZELL_ROCKET" },
			aircraftStock = 100, -- the launcher's own aircraft type in its warehouse
			hint = true, -- a short message to a player who spawns on a launcher
		},
		-- Hit dressing (owner): each object a player destroys is worth rewardValue
		-- (stats money, US$), and the whole site is removed razeSeconds after the first
		-- enemy hit, for good. Kits follow the world's culling, nearest the action first.
		rewardValue = 50000,
		razeSeconds = 600,
	},

	-- Mobile SAM sites (rc_mobilesam; owner): perSide at most (1, or 2 with two or more
	-- active fronts), each shoradCount SHORAD systems and one AAA vehicle of the faction.
	-- Each is based at the side's airbase nearest a front and keeps driving within
	-- radius m of it: to the weakest air defence cover there at needChance, else to a
	-- random point (legMin m or more away, frontStandoff m from a front line, on the
	-- own side), at speed m/s (roads for legs of roadLeg m or more), pausing
	-- pauseSeconds at each point. It stops only while its side's MANTIS has its radar
	-- on (enemy aircraft in its engagement zone) and drives on holdSeconds after that.
	-- Without MANTIS: an enemy aircraft within wezShort (SHORAD) / wezMedium (MERAD) m.
	-- A site that has not moved 50 m in stuckSeconds gets a new destination. A
	-- wiped-out site is replaced at a start for replaceCost of the side's budget.
	mobileSam = {
		enabled = true,
		perSide = 2,
		shoradCount = 2,
		radius = 37040, -- 20 NM
		needChance = 0.6,
		legMin = 4000,
		frontStandoff = 6000,
		speed = 11,
		roadLeg = 6000,
		arriveRadius = 400,
		pauseSeconds = { 60, 240 },
		holdSeconds = 120,
		stuckSeconds = 300,
		tickSeconds = 15,
		wezShort = 12000,
		wezMedium = 30000,
		replaceCost = 60,
		-- Over a restart a site keeps its home while that is still a base of its side
		-- no more than this much farther from the fronts than the best one (m): two bases
		-- nearly as close (Herbststurm Berlin: Altes Lager 12.5 km, Tegel 13.5 km) swapped
		-- places as the front moved and sent the site 69 km across the map.
		keepHomeWithin = 10000,
		-- Medium-range sites (owner: "things like the SA-6 and SA-11"): mediumChance of
		-- a new site is a MERAD preset of the faction whose every part is a vehicle that
		-- drives (mediumTypes, matched in the DCS type): one of each radar and command
		-- post, launcherCount launchers, and one SHORAD vehicle as close-in cover.
		mediumChance = 0.4,
		launcherCount = 3,
		mediumTypes = { "Kub ", "SA-11 Buk", "SA-17 Buk", "BukM3", "IRISTSLM", "HQ-16", "Roland" }, -- (not NASAMS: it does not move in DCS)
	},

	-- Air defence at guarded sites (rc_guards; owner): a dressed objective with a gate
	-- (kitCategories), a forward motorpool or a FOB supply point has `chance` of a
	-- small group from the owner's faction, rolled once per site and saved. Tier by
	-- weight: a MANPADS pair, an AAA vehicle, or a SHORAD vehicle (Tor, Pantsir,
	-- Avenger...); a tier the faction lacks falls to the next one down.
	guards = {
		enabled = true,
		chance = { kit = 0.35, motorpool = 0.5, supply = 0.6 },
		weights = { manpad = 0.5, aaa = 0.25, shorad = 0.25 },
		count = { manpad = 2, aaa = 1, shorad = 1 },
		kitCategories = { "ammo", "fuel", "factory", "ware", "power", "commandcenter", "fob", "derrick" },
		maxGroups = 40, -- live at once, campaign-wide
	},

	-- Player counting for the balance stages (rc_balance; the air caps follow them).
	-- Nothing is despawned when a cap drops; new launches wait. Worked out live, not saved.
	-- enabled = false: the stages see nobody, and the caps stay at the air config's values.
	scaling = {
		enabled = true,
		checkSeconds = 60, -- active players counted this often (coalition.getPlayers)
		riseSeconds = 120, -- a higher count is used after this long (slot switching)
		dropSeconds = 600, -- a lower count after this long (crash and respawn); also when the server empties
	},

	-- Player stats (rc_stats). Score only: banked value never reaches S.budget.
	stats = {
		enabled = true,
		menus = true, -- F10 "Stats" in every player's own group
		file = "RetroCampaign_players.lua", -- all-time stats, server-wide, in persistence.folder
		bankDelay = 10, -- s on the ground, alive, at a friendly base after landing before the pay-out
		baseRadius = 3000, -- m: landing radius of a base without a capture radius
		hitCreditSeconds = 60, -- a death this soon after a player's hit is the player's kill
		impactCreditSeconds = 30, -- ... or this soon after a player's bomb/rocket/missile landed near it
		impactRadius = 100, -- m
		maxTrackedWeapons = 60,
		sweepSeconds = 15,
		messageSeconds = 30,
		-- Kills are worth real-world costs in US dollars (rc_costs, from
		-- docs/real_world_costs.csv; sources in docs/REAL_WORLD_COSTS.md). Stats only:
		-- budgets and procurement stay on Retribution's prices. To change one figure:
		-- costOverrides = { ["T-72B"] = 1500000, [".Ammunition depot"] = 5000000 }
		costOverrides = {},
	},

	-- Player logistics: MOOSE CTLD with Foothold's cargo list, free and unlimited.
	ctld = {
		enabled = true,
		zoneRadius = 2500, -- load zone around each held airfield and FOB (m)
		buildSeconds = 60, -- time to build a vehicle from its crates
		fixedWing = true, -- C-130 and other transports may carry too
		-- C-130J: its own cargo system loads and unloads (MOOSE UseC130LoadAndUnload);
		-- dynamic cargo it unloads is built (UseC130DynamicCargoAutoBuild).
		c130LoadAndUnload = true,
		c130AutoBuild = true,
		-- Groups players put down this close to a FOB or FARP their side holds are
		-- saved and put back at the next mission start (0 = none saved).
		saveRadiusNm = 10,
		-- Player-built FARPs (owner 2026-12-26: ZELL launchers at "the ctld farps").
		-- Foothold's FARP crates were left out of the CTLD list (its own build logic);
		-- this is ours: the FARP crates (export.add_ctld, sub-menu "FARP") build a fuel
		-- and ammo truck pair, and `pads` helicopter pads plus the ZELL launchers
		-- (dress.zell) appear `offset` m behind the build spot, away from the enemy, as
		-- the FARP site pads do (dynamic spawn, stocked). Saved over restarts; a side
		-- keeps `maxPerSide`, the oldest goes when another is built. Needs dressing on.
		farp = { enabled = true, pads = 4, offset = 120, maxPerSide = 3 },
		-- Skill of every group players put down (owner: "expert"). "Excellent" is DCS's
		-- top ground skill (Average, Good, High, Excellent); nil keeps the templates'.
		skill = "Excellent",
		-- Troops and combat vehicles players put down fight on their own (rc_ctld "On
		-- the attack"): they go for an enemy ground unit within engageRadius, else for
		-- the nearer of the nearest enemy unit within huntRadius and the nearest enemy
		-- base within zoneRangeKm (road first), and hold a base from inside holdFraction
		-- of its capture radius until it is theirs, then go on to the next.
		attack = {
			enabled = true,
			troops = true, -- infantry (engineers never: they build and repair)
			-- Cargo that stays where it is put down, by its CTLD sub-menu and by name.
			-- Anything that cannot move (NoMove crates), FOBs, engineers and JTACs always stay.
			holdSubCategories = { ["SAM/AAA"] = true, ["SAM Addon"] = true, ARTY = true, Support = true },
			holdNames = { ["Mortar Squad"] = true, ["Anti-Air Soldiers"] = true, ["Ammo Truck"] = true },
			attackNames = { ["Humvee scout"] = true, ["Scout BRDM 2"] = true }, -- (Support, but they fight)
			engageRadius = 3000, -- an enemy ground unit this close comes first (m)
			huntRadius = 15000, -- enemy ground units looked for this far (m)
			zoneRangeKm = 60, -- enemy bases this far away are goals (km)
			holdFraction = 0.5, -- inside this share of a base's capture radius they stay
			retargetMeters = 250, -- a hunted enemy moved this far: routed again (m)
			checkSeconds = 10, -- a look every ... (s)
			perTick = 4, -- ... for at most this many groups, round robin
			wakeRadiusNm = 5, -- objectives this close to them are kept in DCS (culling)
		},
	},

	-- Combat search and rescue (rc_csar, on MOOSE CSAR; Foothold 6.5.6's design). A downed
	-- pilot is worth what the US Air Force spends to train a pilot of that type
	-- (rc_training, docs/REAL_WORLD_COSTS.md). Rescued: the rescuing player's stats, the
	-- side's budget (that value x the campaign's price rate x budgetFactor) and the pilot
	-- back in a squadron that counts pilots. lossCosts: a pilot captured, killed on the
	-- ground, lost with the helicopter or not picked up within timeoutMinutes costs the
	-- budget the same amount instead.
	csar = {
		enabled = true,
		templates = { blue = "RC CSAR pilot blue", red = "RC CSAR pilot red" }, -- late-activated (converter)
		aiPilots = true, -- AI aircrews come down too
		aiChance = 0.5, -- ... this share of them survives the ejection (Foothold 50 %)
		maxPilots = 10, -- on the map per side; the oldest goes for a new one (Foothold)
		maxRestore = 10, -- put back after a restart per side, newest first (Foothold)
		timeoutMinutes = 120, -- not picked up by then: captured (0 = never)
		goneGraceSeconds = 15, -- a pilot's group gone and not on board: killed after this (MOOSE boards 5 s after the pick-up)
		captureRadius = 3000, -- coming down this close to an enemy airfield, FOB or FARP: captured
		homeRadius = 3000, -- ... to an own one: walks home (pilot back, no reward)
		dropRadius = 1000, -- landing this close to an own airfield, FOB or FARP drops the pilots off
		hoverDistance = 20, hoverHeight = 60, -- winch pick-up (m from the pilot, m above the pilot; Foothold)
		loadDistance = 75, -- landed this close: the pilot walks to the helicopter
		autoSmoke = true, autoSmokeMeters = 2000, -- smoke when a helicopter comes this close
		immortal = true, -- MOOSE default: the enemy cannot kill a downed pilot
		doorsOpen = false, -- doors must be open to load
		pilotWeight = 80, -- kg each, added to the helicopter
		capacity = { ["UH-1H"] = 11, ["UH-60L"] = 11, ["Mi-8MT"] = 24, ["Mi-8MTV2"] = 24, ["CH-47Fbl1"] = 32 }, -- seats
		lossCosts = true,
		budgetFactor = 1, -- x the price rate (budget per real-world $M, from the campaign's aircraft)
		budgetPerMillion = 0.35, -- price rate when no aircraft type has both prices
		valueOverrides = {}, -- training class -> dollars, e.g. { f22 = 15000000 }
		checkSeconds = 20,
		messageSeconds = 20,
		-- AI rescue helicopters for a side's own pilots (Foothold's red CSAR flights; owner
		-- 2026-11-29). sides: which sides send them. A pilot down delayMinutes, not within
		-- clearKm of an enemy base, rangeKm or less from an own airfield, FOB or FARP. types:
		-- the side's own helicopter types in this order, else fallbackType. chainKm: the
		-- next pilot this close is picked up on the way. Lost: none sent for cooldownMinutes.
		aiRescue = {
			sides = { red = true, blue = false },
			flights = 2, -- per side at a time (Foothold 2)
			delayMinutes = 5,
			rangeKm = 74, -- 40 NM (Foothold)
			clearKm = 9.3, -- 5 NM (Foothold)
			chainKm = 18.5, -- 10 NM (Foothold)
			cruiseKmh = 250, cruiseAltM = 150, -- radio altitude
			pickupMeters = 150, pickupSeconds = 20, -- on the ground this close this long: on board
			-- ...or hovering this close (m), this low over the ground or the sea (m), this slow
			-- (km/h): over water DCS's Land task only hovers (owner, 2026-12-27)
			hoverMeters = 60, hoverHeightM = 30, hoverKmh = 15,
			landMeters = 1500, -- landed this close to its base: home
			flightMinutes = 75, -- then it gives up (its pilots go back on the ground)
			cooldownMinutes = 30, -- after a helicopter is lost (Foothold 30)
			tickSeconds = 10,
			types = { "Mi-8MT", "Mi-8MTV2", "UH-60L", "UH-60A", "UH-1H", "CH-47Fbl1", "CH-47D", "SH-60B", "Mi-24P", "Mi-24V" },
			fallbackType = { red = "Mi-8MT", blue = "UH-1H" },
			fuelKg = { ["Mi-8MT"] = 1929, ["UH-1H"] = 631 }, -- when the data file has no figure
		},
		-- F10 map marks (owner 2026-12-01: "orange circle map marks for friendly csar like in
		-- foothold"): a read-only F10 mark point (DCS's orange circle pin) on each pilot waiting
		-- for rescue, seen by the pilot's own side only, as Foothold's: who, type, ADF beacon,
		-- what a rescue pays. Checked every refreshSeconds (pilots gone, AI helicopter assigned).
		marks = { enabled = true, refreshSeconds = 20 },
	},

	-- Testing aids. `menu = true` adds F10 > Campaign > Test with "capture the
	-- nearest enemy front base" for each side. RC.test.capture("Sochi-Adler", "blue")
	-- does the same from a DO SCRIPT trigger.
	-- Campaign test menu (capture a base, deliveries): a testing aid, off on a server
	-- (owner 2026-11-28: "clean up the F10 comm menu"). true puts it back.
	test = { menu = false },

	-- Ground war (plan sections 8.4, 8.6). Live front groups are a small sample of
	-- the deployable force; the rest stays a number at the base.
	ground = {
		enabled = true,
		-- Front cycle refills (owner 2026-11-30): a line slot without a live group gets one
		-- from the base's pool, driving up (leave, below); a SHORAD slot waits shoradMinutes
		-- after its vehicle was lost. Live groups are never respawned.
		refill = { shoradMinutes = 30, clearRadius = 1500 }, -- (no spawn within clearRadius m of an enemy unit or player)
		-- Leaving a base (owner, 2026-12-28: "make sure the ai never just spawn in they should
		-- all have to drive from their motor pool, airbase, or fob"; rc_ground G.leaveFrom).
		-- What joins a front during a mission starts on the supply road out of the nearest
		-- motorpool or forward FOB, else at the edge of the base: fobM m from a FOB's centre,
		-- logistics.airfieldConvoyStart m from an airfield's (clear of its runways), on a road
		-- within roadM m of there. In column: gapM m between vehicles, stepM m between groups
		-- that leave within clearSeconds. Not while a player is within hideM m of that place.
		-- No breakthrough while a new line is on the road, for arriveMinutes at most.
		-- opening: the lines a mission starts with stand at the front; false: they too drive up.
		leave = { opening = true, fobM = 800, roadM = 1500, stepM = 130, gapM = 22, clearSeconds = 60, hideM = 2500, arriveMinutes = 25 },
		-- The second wave (owner, 2026-12-28: "make the fighting on the frontline last a little
		-- longer before a side breaks through", "only 2 waves that can randomly reinforce when the
		-- ai commander feels like it or 40%", "the second wave should already be spawned at the
		-- beginning of the mission and this should only be a beginning of the mission thing";
		-- rc_ground G.planWaves, G.secondTick). At a mission's start a line stands with `first`
		-- of its groups, at least minGroups; the rest wait `behind` m behind it (not at a quiet
		-- front, which is kept thin). They move up
		-- together when the line is down to callAt of its vehicles, or when the commander
		-- calls them, by chance about once in commanderMinutes (nil: never), sooner when
		-- attacking, on his main effort and with an aggressive doctrine, never before
		-- commanderFirst minutes or on a slow server; also when the fight comes to them. Until they are in the line the
		-- side is not broken through. Later losses are made good from the bases (leave).
		-- minUnits: vehicles a line group has at least, as far as the base has them.
		-- enabled = false: the whole line at the front at once, as before.
		waves = { enabled = true, first = 0.6, minGroups = 5, minUnits = 3, behind = 5000, callAt = 0.4,
			commanderMinutes = 30, commanderFirst = 10 },
		-- At a deploy (mission start, a new front after a capture) every line group spawns
		-- deployBack m behind its place, toward its base, and drives up into it (at most
		-- 0.6 x the way back to the base; the main front's frontfocus.mainFront.startBack
		-- when that is farther). Under minRoadLeg it drives straight, with no road search.
		-- 0 = spawns in its place, as before.
		deployBack = 1000,
		maxGroupsPerSidePerFront = 5, -- line groups per side and front (plus artillery, roadblock)
		maxUnitsPerGroup = 4,
		groupSpacing = 700, -- metres between groups along the front
		advanceSpeed = 8, -- m/s off road
		captureCheckSeconds = 30,
		liveSeconds = 120, -- reinforcements, pushes, fire missions, convoy arrivals
		-- The live pass is worked through in slices so no frame carries all of it (owner,
		-- 2026-12-02: DCS froze every 2 minutes while a front broke through). Each slice
		-- runs steps (a group, a front's push, one group's route, ...) for about budgetMs,
		-- then waits `seconds`; a pass takes a few seconds. stepsWithoutClock: steps per
		-- slice where os.clock is missing. A single step over slowStepMs is named in the log.
		liveSlice = { budgetMs = 8, seconds = 0.1, stepsWithoutClock = 6, slowStepMs = 60 },
		-- How far behind the front line each class stands when holding (min, max, m)
		depth = {
			INFANTRY = { 900, 1400 },
			TANK = { 1300, 1900 }, IFV = { 1700, 2400 }, APC = { 1900, 2600 }, RECON = { 1500, 2200 },
			ATGM = { 2400, 3100 }, SHORAD = { 3500, 5000 }, ARTILLERY = { 7000, 9500 },
		},
		-- ...and how far short of the line it stops when attacking: the two lines end
		-- up 0.8 to 2.4 km apart and fight; nobody drives through.
		standoff = { TANK = 400, IFV = 600, APC = 800, RECON = 700, ATGM = 1200, INFANTRY = 300 },
		retreatDistance = 4000,
		retreatHold = 1500, -- a retreat stops this far in front of the own base, never past it
		infantryGroupsByAir = 4, -- helicopters keep bringing infantry up to this many groups
		infantrySize = 6, -- soldiers per squad (mechanised or helicopter-borne)
		-- Mechanised squads: every IFV/APC group of the line or a reinforcement brings a
		-- squad. It rides until the carrier is near where it was sent, gets out and
		-- advances on foot (and with every push); when its side falls back the carrier
		-- picks it up again. Soldiers come from a manpower pool per base (saved): one
		-- squad per IFV/APC the base owns.
		squads = {
			enabled = true,
			maxPerSidePerFront = 3, -- squads (mounted or on foot) per side and front
			dismountAt = 600, -- the squad gets out when its carrier is this close to where it was sent (m)
			footSpeed = 3.5, -- m/s on foot
			pickupRadius = 250, -- carrier and squad this close: the squad is back in (m)
			pickupTimeout = 900, -- a carrier that has not reached its squad by then leaves it to walk (s)
			fallBack = 1000, -- a squad this far beyond its own line (the line fell back) is picked up (m)
			cutOff = 2500, -- a squad with no carrier this far beyond its own line is lost (m)
			regrowPerTurn = 0.25, -- manpower regained per economy.rateHours (pro rata at each front cycle), as a share of the base's maximum
		},
		-- A base with several fronts shares its deployable vehicles between them: every
		-- front gets at least this many (as far as the base has them), the rest by the
		-- enemy's deployable at each front. Artillery and roadblocks come out of what is left.
		frontShare = { minPerFront = 2 },
		-- Enemy line groups past the own line (or no own line on a front): the base
		-- sends an interception group from its reserve, or asks for supplies.
		intercept = {
			enabled = true,
			passMargin = 1500, -- an enemy group this far behind the rearmost own line group has got past (m)
			baseArea = 3000, -- with no own line: enemy groups that have left this area of their own base (m)
			cooldownSeconds = 600, -- per front, between interception groups or supply demands
			maxPerFront = 2, -- interception groups out per side and front
			groupSize = { 2, 4 },
			budget = 15, -- paid from the side's budget per group
			fuel = 2, ammo = 2, -- tons taken from the base's stock (with logistics on)
			demandSeconds = 1800, -- a base that could not pay is served first by the convoy dispatcher this long
		},
		-- Ground units of both sides inside a base's capture radius: the zone is drawn
		-- purple and the attacker's line groups this close hunt the defenders down.
		contest = {
			enabled = true,
			huntRadius = 8000, -- m from the base
		},
		artillery = true,
		artilleryRounds = 6, -- per fire mission
		-- Every shell is a weapon DCS simulates and sends to every client. Fire missions
		-- (and counter-battery) whose battery or aim point is within radiusNm of a player
		-- fire at most roundsPerMinute rounds a minute together; the rest are skipped.
		-- roundsPerMinute = 0: no cap.
		artilleryNearPlayers = { radiusNm = 15, roundsPerMinute = 12 },
		-- Fire missions on what the line sees (idea from AIEN): a battery fires at the
		-- enemy group of its front that one of its side's line groups sees within
		-- spotRange (line of sight), within maxRange of the battery; with no sighting,
		-- at the enemy line as before.
		-- blindChance: with nothing in sight a battery fires at the enemy line only this
		-- often (owner: craters and wrecked map buildings made the campaign laggier).
		artillerySpot = { enabled = true, spotRange = 6000, maxRange = 25000, blindChance = 0.25 },
		-- Counter-battery (AIEN): a battery that fires is located by a live, powered
		-- enemy SAM or EWR site within radarRange; the nearest enemy battery within
		-- maxRange answers at the firing position after `delay` s (+-35 %), with `chance`.
		counterBattery = { enabled = true, radarRange = 50000, maxRange = 25000, delay = 160, chance = 0.7 },
		-- Hit reactions (ideas from AIEN, rebuilt for speed; owner 2026-12-02: "build
		-- whatever you recommend with performance in mind"). When DCS reports one of our
		-- ground groups hit: one table lookup per hit, a group reacts at most every
		-- minGap s (a gun burst is dozens of hits), and nothing searches the map. Each
		-- part has its own switch; enabled = false turns them all off.
		hitReactions = {
			enabled = true,
			minGap = 5, -- s between two reactions of one group
			sweepSeconds = 5, -- how often the one shared timer ends suppressions and scatters (only while any wait)
			logMinutes = 30, -- a line with the totals in the log at most this often (at a hit)
			-- 1. Memory: where a ground shooter stood (not aircraft or ships). Batteries of
			-- the side that was hit fire there first, before what their line sees (no
			-- line-of-sight checks), within artillerySpot.maxRange: the freshest place
			-- younger than memorySeconds, `shots` fire missions per place. A shooter still
			-- within `follow` m of it is aimed at where it is now. Not kept when the
			-- shooter was within dangerClose m of the group it hit (shells on our own).
			-- Places within `merge` m are one; at most `keep` per side. radius: aim spread (m).
			memory = { enabled = true, memorySeconds = 600, shots = 1, follow = 600, dangerClose = 600, merge = 300, keep = 12, radius = 150 },
			-- 2. Suppression: infantry (and these classes) hit by aircraft, ships or
			-- artillery hold fire for `seconds` (min, max), then fire again; not again
			-- until `cooldown` s after that.
			suppress = { enabled = true, seconds = { 15, 45 }, cooldown = 120, kinds = { infantry = true }, classes = { INFANTRY = true, ATGM = true } },
			-- 3. Dismount: a carrier hit with its squad aboard lets it out (a front group,
			-- or a reinforcement within `within` m of where it is going; not in a retreat).
			dismount = { enabled = true, within = 4000 },
			-- 4. Scatter: a convoy or battery hit from the air disperses (DCS's own
			-- dispersal, `seconds` s at a time) for the next `window` s, then keeps its
			-- formation again. Stuck checks wait while it scatters. Line groups never scatter.
			scatter = { enabled = true, seconds = 120, window = 300,
				kinds = { convoy = true, repair = true, attackconvoy = true, artyconvoy = true, arty = true } },
		},
		roadblocks = true,
		roadblockDistance = { 5000, 9000 }, -- behind the front, on the own supply road
		reinforceSeconds = { 480, 900 }, -- pause between reinforcement groups per front
		pushStep = { 2000, 3500 }, -- metres an attacker steps forward when the enemy line is gone
		convoys = true,
		convoySpeed = 14, -- m/s on road
		-- Convoys are minConvoyTrucks..maxConvoyTrucks vehicles (owner, 2026-11-26: 4,
		-- after 5-10 was tried), in a column on the road. convoyEscortChance of them
		-- take one air defence vehicle of the faction (AAA or SHORAD) in the middle.
		minConvoyTrucks = 4,
		maxConvoyTrucks = 4,
		convoyEscortChance = 0.15,
		convoyArrivalRadius = 2000,
		-- ...or roadEndRadius m from the end of its road, if that is within roadEndKm of the base.
		-- (On The Ramtha Line every road ends 4 to 7 km from the base's centre: no convoy ever
		-- arrived there, in any of the owner's four logs.)
		roadEndRadius = 500, roadEndKm = 10,
		convoyTimeout = 3 * 3600, -- a convoy still on the road after this is recalled
		-- Convoys do not spawn on top of one another: one whose start is within
		-- convoySpawnSpacing metres of a start used less than convoySpawnGap seconds ago
		-- waits its turn (checked every liveSeconds, so in practice one per check).
		convoySpawnGap = 90, convoySpawnSpacing = 1500,
		-- Stuck vehicles (after Pretense's group monitor): a convoy or reinforcement whose
		-- lead moved less than minMove metres in `seconds` is sent again from where it
		-- stands (DCS pathing); after `reroutes` tries a convoy is recalled (its load
		-- goes back) and a reinforcement goes back to its base.
		-- A convoy that has not moved for convoySeconds first drives off road to its own
		-- road unstickAhead m on (x the try), then on along it (2026-12-02: trucks stuck at a depot).
		stuck = { enabled = true, seconds = 480, minMove = 60, reroutes = 2, convoySeconds = 240, unstickAhead = 300 },
		-- DCS alarm state (0 auto, 1 green, 2 red) by record kind; line groups are red. Some
		-- vehicles, and soldiers, do not drive or walk while their group is red (owner's log
		-- 2026-12-23: the walking squads stood after 14 of 15 orders, a supply convoy after
		-- 4 of 6). On auto DCS makes them ready itself when a threat comes. A convoy that
		-- stands anyway is sent on in green until it moves.
		alarm = { line = 2, convoy = 0, repair = 0, infantry = 0 },
		supplyStrength = 0.05, -- base strength a full convoy adds on arrival
		-- Where a group may stand: not in water, not on a steep slope, and if possible
		-- with line of sight to the front. Tried near the wanted point, roads first.
		maxSlope = 0.18, -- rise over run
		roadSnap = 2500, -- use the nearest road point if it is this close (m)
		-- How the line faces and how front groups drive (owner, 2026-12-01: "fix the
		-- supply lines snapping directions ... make the frontline ai prefer more roads and
		-- open terrain for movement unless they get stuck or are in trouble ... make sure
		-- the ai will still ford rivers"; units also stood in a harbour on Germany).
		routing = {
			enabled = true,
			-- The line's heading is the direction of the supply route over `window` m
			-- either side of the line (not the one road segment it falls on, which flipped
			-- the whole line where the road bends), blended `axisBlend` (0..1) toward the
			-- straight base-to-base direction. The line also moves ALONG the route
			-- instead of straight on from where it started.
			window = 2500, axisBlend = 0.3,
			-- Road first: a front group sent `minRoadLeg` m or more drives to the nearest
			-- road (within `roadSearch` m of where it is and of where it goes), along the
			-- roads (DCS "On Road" pathing, bridges included), and only the last stretch
			-- off road. Not when the road way is more than `maxDetour` x the straight one.
			roadFirst = true, minRoadLeg = 1500, roadSearch = 1500, maxDetour = 2.5,
			-- Every route is made easy for DCS before it is sent (G.easyRoute; easyWays =
			-- false: as it is): DCS searches one way at a time, gives up after some 20 s
			-- ("CREATING PATH MAKES TOO LONG" in dcs.log), and the server slows meanwhile.
			-- Off road: waypoints at most `maxOffRoadLeg` m apart over ground no steeper
			-- than `maxSlope` (0.45 = 24 degrees, measured every `slopeStep` m), found on a
			-- grid of `landStep` m; fords cost `fordCost` times their length more. Legs under
			-- `landMin` m are left alone. On road: waypoints on the road, up to `roadReach` m
			-- away. No way at all: not sent, and not tried again for `noWaySeconds`.
			easyWays = true, maxOffRoadLeg = 2000, maxSlope = 0.45, slopeStep = 125, landStep = 250,
			fordCost = 8, landMin = 400, onRoadWithin = 150, roadReach = 5000, noWaySeconds = 600,
			-- A group on its way is not sent again for a place within `keepMeters` of the old
			-- one, or within `keepShare` of what it still has to drive (0 = always sent).
			keepMeters = 300, keepShare = 0.25,
			-- The first logWaysMinutes of a mission: the orders sent, and the groups that stood
			-- still stoodSeconds after theirs (moved under stoodMeters), once a minute (0 = off).
			logWaysMinutes = 120, stoodSeconds = 50, stoodMeters = 20,
			-- The supply roads are searched once at the start, one leg a frame, at most
			-- `checkTries` searches a leg (G.checkRoads).
			checkRoads = true, checkTries = 6,
			-- Off road instead, straight to where it goes: `troubleSeconds` after the
			-- group lost a vehicle or had an enemy within `contactRadius` m, and
			-- `stuckSeconds` x 3 after it made less than `stuckMove` m in `stuckSeconds`
			-- (then back on the road if it is stuck off road too).
			troubleSeconds = 300, contactRadius = 3000, stuckSeconds = 300, stuckMove = 60,
			-- Only enemy ground units within contactRadius count (aircraft overhead do not),
			-- and trouble sends a group straight on only when it has `troubleMaxLeg` m or
			-- less to go; farther, it keeps to the road (owner, 2026-12-27: motorpool groups
			-- drove 10 km across country into trees and buildings; 0 = always straight).
			troubleMaxLeg = 4000,
			-- A leg of `longLeg` m or more looks for its roads up to `longLegSearch` of its
			-- length from either end (at most roadReach m), and takes them while the off-road
			-- ends add up to less than `longLegOffRoad` of the straight way.
			longLeg = 4000, longLegSearch = 0.35, longLegOffRoad = 0.6,
			-- Every spawned vehicle and every place a group is sent to stop at is on land
			-- (not WATER or SHALLOW_WATER); one that is not is moved to the nearest land
			-- within `waterNudge` m. Waypoints on the way are left alone, so groups still
			-- ford rivers and cross bridges.
			waterNudge = 1500,
			-- Road searches (DCS land.findPathOnRoads) can take seconds in one frame where
			-- there is no road way (an island). Each answer is kept: a leg whose road ends lie
			-- within `pathReuse` m of a known way, or within `failReuse` m of one with no road
			-- way, takes that answer. At most `pathCacheSize` kept (0 = search every time);
			-- a search of `slowSearchMs` or more is named in the log.
			pathReuse = 1500, failReuse = 3000, pathCacheSize = 300, slowSearchMs = 250,
			-- A group sent within `pickReuse` m of where it was last sent keeps that road
			-- choice without a new search (0 = search every time). Work that can search
			-- (a deploy's routes, a line re-route) runs one group a frame (`spreadFrames`;
			-- false = all at once, as before). Every `logMinutes` (0 = never) a "ground:
			-- roads" line in the log counts the searches.
			pickReuse = 1500, spreadFrames = true, logMinutes = 30,
			-- With front focus on, a deploy's routes wait for its next pass (it spreads a
			-- fresh line about a second later), at most `holdSeconds`: one road search
			-- per group instead of two. false = routed straight after the deploy.
			holdForSpread = true, holdSeconds = 10,
		},
		-- The front moves all the time. An attacking side creeps forward; kills add
		-- momentum (air kills, i.e. CAS, count most), momentum adds speed, and ground
		-- gained is strength taken from the enemy base and given to the own one, so
		-- the line (which is drawn from base strength) moves with it. Strong momentum
		-- calls an assault group up from the base: pushes are carried by units.
		momentum = {
			creep = 60, -- metres per live tick while attacking
			-- A breakthrough's next push waits until half its groups are this near their
			-- places from the last one (0 = no wait), at most pushMaxWait s.
			pushCatchUp = 1500, pushMaxWait = 600,
			step = 350, -- extra metres per live tick at full momentum
			perKill = 0.06,
			perAirKill = 0.15,
			decay = 0.9, -- per live tick
			contact = 0.5, -- speed factor while the enemy line still has units, at parity...
			-- ...rising to full speed at this superiority (units on the line, own : enemy).
			-- At it, a side with at least `breakthroughLead` of momentum lead breaks
			-- through and drives on toward the enemy base, as when the enemy line is gone.
			breakthroughRatio = 3,
			breakthroughLead = 0.2,
			-- Siege: an attacking line that has stood at the edge of the enemy base (as
			-- close as creeping goes, 3.5 km) this long, not outnumbered on the line
			-- (own >= siegeRatio x enemy), assaults the base (overnight run: a front
			-- froze for 3.5 campaign hours against a line on RETREAT).
			siegeSeconds = 1200,
			siegeRatio = 1,
			siegeWithin = 8000, -- m from the enemy base; a line farther away is not besieging
			rerouteEvery = 400, -- move the groups when the line has moved this far (m)
			-- Momentum needs manpower close behind it: full speed when the nearest
			-- base, FOB or motorpool is within supportNear of the line, none beyond supportFar.
			supportNear = 12000,
			supportFar = 40000,
			-- The side with more momentum gets more units: above `surgeAt` of lead
			-- over the enemy, reinforcements come faster and up to `surgeGroups`
			-- extra groups may stand in the line (they still come out of the base).
			surgeAt = 0.1,
			surgeGroups = 3,
			surgeInterval = 0.35, -- reinforcement pause x this at full lead
			assaultAt = 0.5, -- momentum that sends an assault group from the base...
			assaultCost = 0.15, -- ...and what that costs (the push goes on behind the new group)
		},
		-- Supply at front bases that are fed by convoy (plan 10.5): it falls each turn
		-- and rises when a convoy arrives; low supply shrinks the deployable force.
		-- Forward infrastructure each side places for itself (plan section 11): a
		-- motorpool when its line is far from any support point, a FOB when it is
		-- very far. Both sit on the own supply road, cost budget, are saved, can be
		-- attacked, and are where reinforcements and assault groups start from.
		emplace = {
			enabled = true,
			motorpoolWhen = 18000, -- nearest support point farther than this from the line
			motorpoolBehind = { 9000, 14000 }, -- placed this far behind the line
			motorpoolCost = 20,
			fobWhen = 35000,
			fobBehind = { 16000, 22000 },
			fobCost = 60,
			-- Overrun (owner): enemy ground units within overrunRadius and none of its own
			-- side there, or left overrunDepth inside enemy ground; a line that only fell back
			-- past it leaves it standing. Its trucks are blown up (overrunPower), not despawned.
			overrunRadius = 1500, overrunDepth = 3000, overrunPower = 150,
			perTick = 1, -- new FOBs/motorpools per ground tick, campaign-wide (spreads the spawn load)
			-- Inside the sliced ground pass, a new emplacement's trucks and supply point, then a
			-- FOB's command post, then its pads each get a step (a frame) of their own (owner's
			-- dcs.log 2026-12-02: one emplacement step took 70 to 201 ms). false = all in one step (old).
			dressSteps = true,
		},
		supplyPerTurn = 0.25,
		supplyPerConvoy = 0.5,
	},

	-- Logistics (plan section 10). Amounts are abstract tonnes.
	logistics = {
		enabled = true,
		-- What a base wants to hold
		fuelBase = 500, fuelPerAircraft = 50, fuelPerVehicle = 4,
		ammoBase = 60, ammoPerAircraft = 4, ammoPerVehicle = 2,
		storageFactor = 1.5, -- a base can hold this many times its target
		reserve = 0.6, -- a supplier keeps this share of its own target
		-- Production per living building and economy.rateHours (paid pro rata every economy tick)
		fuelPerSite = 150, -- fuel depot, oil platform, derrick (was 120)
		ammoPerFactory = 50, -- (was 40)
		-- Per airfield and rateHours, for a side whose campaign has no producer of that resource
		-- (Syria North's blue has no ammunition factory: was 30).
		airbaseTrickle = { fuel = 150, ammo = 200 },
		-- Use
		-- Per deployed vehicle and rateHours, taken as it goes (every ground live tick).
		-- Raised from 1.0 / 0.3 after the Golan Heights run, where a front used so
		-- little that no convoy was ever needed in a session.
		-- Raised again (owner, after the Syria North run: "more cost for everything to
		-- create more demand"). Measured over a stubbed day, production had been 3 to 8
		-- times what each side used; with these it is about 1.2 to 3 times.
		frontFuelPerVehicle = 8.0,
		frontAmmoPerVehicle = 3.0,
		ammoPerFireMission = 1.5,
		-- Plan 10.3: the war must never freeze. A base that still has an open road to
		-- another own base never falls below this share of its targets; a base that
		-- is cut off gets nothing. Carriers and LHAs replenish at sea every economy tick.
		trickle = 0.3,
		frontShareLead = 0.25, -- a front base supplies another front base only if this much better off
		seaTrickle = 0.5, -- a base with a shipping lane to an own base never falls below this
		ammoPerAttackSortie = 5, -- per aircraft (was 1.5)
		ammoPerAirSortie = 1, -- per aircraft on CAP, escort, sweep or intercept (missiles)
		-- Transport
		truckLoad = 60, -- tonnes per convoy truck
		maxConvoysPerSide = 3,
		resupplyBelow = 0.85, -- a base asks for a convoy below this supply level
		-- Routine traffic (owner: supply must be seen moving): a front base above
		-- resupplyBelow still gets a convoy every this many seconds while it has room
		-- for a truckload below its storage limit (storageFactor x target)...
		routineConvoySeconds = 2400,
		-- Routine runs use at most maxConvoysPerSide minus this many convoy slots: the
		-- rest wait for a base below resupplyBelow, a newly taken base or a supply demand.
		routineConvoyReserve = 1,
		-- ...and per side, every this many seconds, the front base with the most room
		-- gets a load flown in (helicopter or transport plane) from a rear base's stock.
		frontAirSupplySeconds = 1800,
		airBridgeBelow = 0.95, -- the airfield lowest on supply below this gets a transport flight
		-- A convoy that would be on the road longer than this (at ground.convoySpeed)
		-- is flown instead, by helicopter or transport plane, from a rear base's stock.
		-- Without a free aircraft the convoy drives anyway. Bought vehicles always drive.
		maxConvoySeconds = 3600,
		-- Bought vehicles on a drive longer than maxConvoySeconds are flown (owner): a
		-- transport helicopter carries vehicles up to heliTons to the base itself, a cargo
		-- plane up to planeTons (or one tank) when the base is an airfield (no planes for FOBs).
		-- Without a free aircraft the convoy drives. Weights by class (t).
		vehicleAirlift = { enabled = true, heliTons = 12, planeTons = 40,
			tons = { TANK = 45, IFV = 14, APC = 12, ATGM = 10, RECON = 8, SHORAD = 12, ARTILLERY = 20, default = 15 } },
		-- Convoys and helicopters together (owner): a convoy that lost trucks on the road
		-- is made up by a supply flight at once (when the base is still below
		-- resupplyBelow and an aircraft is free). A base with a convoy on the way gets
		-- no supply flight and the other way round, and a convoy comes from the stocked
		-- base nearest along the road chain, loading at its supply site nearest the
		-- destination.
		airTopUp = true,
		-- The simulated rear (owner): every `seconds`, hubs (bases next to an own front
		-- base) below hubFill of their target, and rear bases below resupplyBelow, are
		-- filled from rear bases with a surplus by road, at most `tons` per base and
		-- tick, with nothing on the map. Convoys drive only hub -> front base; supply
		-- flights go only to front and hub fields, FARPs and FOBs.
		rearFlow = { enabled = true, seconds = 600, tons = 120, hubFill = 1.3 },
		-- Transport stock (owner): each side keeps at least this many transport
		-- helicopters and cargo planes (owned and on order; procurement buys them
		-- first), and a new campaign fills its transport squadrons to it at turn zero.
		transport = { helicopters = 6, planes = 2, startFill = true },
		-- Share of supply convoys that load at one of the sending base's own supply
		-- sites (ammo depot, factory, fuel depot, warehouse, derrick) instead of at the
		-- base itself. A site within infrastructureMinDistance of the destination,
		-- or far behind the sending base, is not used. Owner (Noisy Cricket): every
		-- convoy that can, so none loads on an airfield; what the sites make reaches
		-- their own base without trucks (production goes straight into its stock).
		convoyFromInfrastructure = 1.0,
		-- A convoy that loads at the base itself (no living supply site, or bought
		-- vehicles) starts this far along its road from an airfield's centre, clear of
		-- runways and taxiways (it was 800 m: a convoy stood on Bandar Abbas's taxiway);
		-- 800 m from a FOB or FARP. Never past 40 % of the road.
		airfieldConvoyStart = 3500,
		infrastructureMinDistance = 5556, -- 3 NM
		infrastructureBehind = 20000, -- a site may be at most this much farther from the destination than the base
		infrastructureRoadSnap = 2500, -- the convoy starts on the nearest road this close to the site
		-- Where a convoy from a supply site starts (2026-12-02: trucks stood among a tank
		-- farm's tanks and never moved): a road point `clear` m beyond the site's farthest
		-- target and at least minRadius from its centre, probed in `directions` directions,
		-- from which DCS finds a road to the convoy's route (the best pathTries are tried);
		-- else the convoy's own road where it passes the site. A site whose convoy got stuck
		-- anyway is no start for badSeconds.
		siteStart = { clear = 150, minRadius = 300, directions = 12, pathTries = 4, badSeconds = 7200 },
		-- Bridges
		bridgeDistance = 250, -- a dead bridge this close to a road cuts it (m)
		-- Route graph (rc_graph, plan 10.1): with its road cut, a convoy between two
		-- neighbouring bases takes the cheapest other road through own bases, if that is
		-- at most this many times as long as the straight line; else none drives.
		detourFactor = 2.5,
		bridgeRepairMinutes = 360, -- a cut road is open again after this (was 2 turns = 12 h), x repair factor
		-- DCS warehouses
		syncWarehouses = true, -- airfield jet fuel <-> DCS warehouse
		syncSeconds = 300,
	},

	-- Ships engage aircraft and missiles only, never surface targets (owner decision).
	-- DCS offers this option ("restrict targets", id 28) for vehicles; whether the
	-- naval AI honours it is unverified.
	ships = { airTargetsOnly = { blue = true, red = true } },

	-- Scheduled reset: after this many hours the state is saved and the mission ends
	-- (the .miz ends when the flag is set; a dedicated server then reloads its list).
	-- The scheduled restart. Owner (overnight runs): at `hours` the state is saved and
	-- the mission loads its own .miz again (the Mission Editor's Load Mission action,
	-- a_load_mission, run with net.dostring_in as MOOSE's UTILS.LoadMission does), so
	-- the server goes on by itself. The file: missionFile if set, else the converter's
	-- <Saved Games>/Missions/<missionFolder>/RetroCampaign_<campaign>.miz. Without the
	-- file, or if the mission is still running fallbackSeconds later, `flag` is raised
	-- and the mission's End Mission trigger ends it (the old behaviour).
	restart = { enabled = true, hours = 6, warnMinutes = { 15, 5, 1 }, flag = 7701,
		reload = true, missionFile = nil, missionFolder = "RetroCampaign", fallbackSeconds = 120,
		-- A side that holds no zone has lost (owner 2026-12-01: "once all the zones are
		-- clear send a message in chat with a restart to 0"): everyone is told, and after
		-- wonMinutes (default 30) the campaign starts again from turn zero. The won save
		-- is kept (<campaign>_state.won-<hours>.lua and the backups); player stats stay.
		resetOnWin = true, wonMinutes = 30, wonWarnMinutes = { 15, 5, 1 } },

	-- The test mission (rc_selftest; owner 2026-12-06: "multiple day runs take too long
	-- and are not reliable with player counts"). Off in every normal mission;
	-- tools/make_test_mission.py turns it on in RetroCampaign_<campaign>_TEST.miz, with
	-- short timers and its own save. Stand-in players: AI aircraft flying the sides'
	-- own squadron loadouts over the fronts, counted as players by the campaign
	-- (coalition.getPlayers). Their total changes to a new random number between min
	-- and max every changeMinutes (owner: "around from 2-10 players"); one shot down
	-- comes back after respawnSeconds; each goes home after lifeMinutes. buildId: a new
	-- test mission (another id) starts a new test and clears the old TEST saves.
	selftest = {
		enabled = false,
		buildId = nil,
		standIns = { enabled = true, min = 2, max = 10, changeMinutes = 10, respawnSeconds = 120, lifeMinutes = 45,
			attackAltitude = 4000, fighterAltitude = 7500, startBackMeters = 25000 },
		checkSeconds = 5,
		captureAtMinutes = 18, -- start 1: one base taken by force at this mission time
		win = true, -- start 2: every base of red taken, the campaign won and reset
	},

	-- Safety net for missed death events: living spawned units are re-checked in slices.
	reconcileSeconds = 30,
	reconcileUnitsPerSlice = 150,

	-- Airbase ownership: stop DCS capturing bases by itself; the campaign decides.
	controlAirbaseOwners = true,

	-- F10 drawings, always visible to everyone (plan section 12).
	draw = {
		bases = true,
		infrastructure = true,
		-- Strike targets (docs/research/target_map_markings.md, proposal A-lite): a site
		-- ring and a label for everyone, one box per living target building (removed
		-- when it dies), and an optional plate for theatre zoom placed clear of others.
		targetDetail = "all", -- who sees the building boxes: "all", or "enemy" (the side attacking the owner)
		plates = false, -- plates (square + code): off since the first DCS run (2026-11-28): a square
		-- scales with the map but DCS text keeps its screen size, so no plate size fits every zoom.
		-- The site code is in the label instead ("BASILISK  FUEL  8/8").
		plateHalf = 600, -- half-size of a plate (m); shapes are drawn in metres and scale with zoom
		ringMargin = 120, -- the ring runs this far outside the farthest target building (m)
		ringMin = 150, -- smallest ring radius (m)
		boxMargin = 8, -- a building box is this much larger than the building on every side (m)
		boxFallback = 25, -- box size when the footprint is unknown (m)
		siteFontSize = 14, -- (owner after the first map test: text slightly larger, +2 everywhere)
		plateFontSize = 14, -- the code on a plate (FUEL, AMMO, FOB, MP...)
		attackSeconds = 600, -- S2: a site hit within this long reads UNDER ATTACK (s)
		-- How a strike target site looks, all in one place (owner, 2026-12-01: "make the
		-- strike target boxes into small red dots and make the entire drawing stand out a
		-- little more so people know where to bomb and what building to hit").
		-- Shapes are in metres and scale with the map; text keeps its screen size.
		-- DCS has no line width, so the ring is drawn ringLines times, ringStep m apart,
		-- which reads as one thick line.
		targetLook = {
			dotRadius = 18, -- each living target building: a filled dot this wide at its centre (m)
			dotColor = { 0.45, 0.00, 0.00, 1 }, -- dot outline (dark red)
			dotFill = { 0.95, 0.05, 0.05, 0.65 }, -- dot body (bright red, a little see-through so the building shows: owner 2026-12-02)
			ringColor = { 1.00, 0.55, 0.00, 1 }, -- site ring (deep orange: reads on green and on town beige)
			ringDead = { 0.40, 0.40, 0.40, 0.9 }, -- ring once every target building is down
			ringLineType = 1, -- 1 solid, 2 dashed (the old look)
			ringLines = 3, -- rings drawn side by side for a thicker line (1 = a single thin line)
			ringStep = 5, -- metres between them
			ringFillAlpha = 0.10, -- the inside is tinted in the owner's colour this strongly (0 = none)
			-- The label is quieter than a base's (baseLook): the plain coalition colour on a
			-- lighter background, a little smaller (owner 2026-12-28; it was the other way round).
			labelFontSize = 14,
			labelBack = { 1, 1, 1, 0.55 },
			-- labelBlue, labelRed, labelNeutral: text colours (default: RC.colors)
		},
		-- FOB, ship and airfield labels ("Gori FOB", "Kutaisi  RUNWAY OK"): these stand out.
		baseLook = {
			labelFontSize = 16,
			labelBack = { 1, 1, 1, 0.85 }, -- label background (more solid than other labels)
			labelBlue = { 0.05, 0.22, 0.80, 1 }, -- label text, a shade darker than the coalition colour
			labelRed = { 0.78, 0.04, 0.04, 1 },
			labelNeutral = { 0.30, 0.30, 0.30, 1 },
		},
		-- map_drawing_overhaul.md: in-place setters (U1). false = remove and redraw.
		setters = true,
		-- Bases (B1 to B3).
		baseStatus = true, -- B1: the owner's own "Kutaisi  RUNWAY OK" label under each airfield
		statusFontSize = 13,
		statusOffset = 1200, -- status text this far below a base's ring (m)
		statusSeconds = 600, -- a status line changes at most this often (s)
		capturedSeconds = 1800, -- B2: a fresh capture keeps a ring and "CAPTURED" this long (s)
		flash = false, -- B3: contested bases flash (setMarkupColor every flashSeconds); sync untested
		flashSeconds = 1,
		flashMax = 3, -- at most this many bases flash at once
		-- FOBs and motorpools (E1, E2).
		emplacementScale = 0.6, -- their plates are this fraction of a target plate (draw.plates only)
		emplacementFill = 0.35, -- opacity of their owner-coloured fill (draw.plates only)
		emplacementRadius = 400, -- without plates: an owner-coloured ring this wide (m) and a FOB / MP label
		farpPads = true, -- E2: a "FARP pad" label at each forward FOB, own coalition only
		-- Routes (R1): one closed freeform per route instead of a line per segment. Off
		-- until it is seen in DCS that a zero-area shape draws as a line.
		routeShapes = false,
		-- Intel (T1, X1, X2).
		intel = {
			samMemory = false, -- T1: an enemy SAM that fired is remembered by the side it fired at (ring + text). Off: owner 2026-12-02 "delete the sam warnings"
			samSeconds = 2700, -- ...for this long after its last shot (s)
			samMax = 15, -- per side; the oldest is forgotten first
			samRange = 15000, -- ring when neither the site nor the missile gives a range (m)
			samRangeMax = 80000, -- never a larger ring (m)
			samMove = 500, -- a site that fired again this far away is moved (m)
			fighting = true, -- X1: a mark where ground units died recently, for everyone
			fightText = "X", -- in the colour of the side that lost the unit (owner: blue deaths a blue X)
			fightSeconds = { 600, 1200 }, -- each mark goes after a random time in this range (owner: 10 to 20 min)
			fightMax = 12,
			fightMerge = 2000, -- deaths this close share one mark (m)
			mainEffort = true, -- X2: "MAIN EFFORT: capture <base>", own coalition only
		},
		-- U3: a budget per part of the map (a warning, logged once each).
		budgets = { front = 60, targets = 900, bases = 250, routes = 400, emplacements = 120, texts = 150, intel = 60, csar = 20 },
		iconSize = 2200, -- half-size of a forward emplacement icon (x0.7) and a road-cut cross (x0.6) (m)
		baseIconSize = 2600, -- half-size of a FOB or ship icon (m)
		iconFill = 0.55, -- opacity of an icon's body
		routes = true,
		refreshSeconds = 120, -- bases, routes and sites redrawn this often (a capture redraws its base at once); was 60
		markIdBase = 7700000, -- mark ids share one space with every other script
		-- A warning only. Dust To Dust ran 6 h with about 1,980 marks without trouble
		-- (it warned at 1,872 against the old 1,200).
		markBudget = 2500,
		-- The smooth front line (plan section 9).
		front = {
			enabled = true,
			-- redrawn this often when a line group has moved (was 300: with the redraw check on the
			-- drawn edges, owner 2026-12-27, a line that moved stands at most a check behind)...
			seconds = 120,
			checkSeconds = 120, -- ...checked this often (was 60)...
			redrawDelaySeconds = 3, -- ...and this soon after a large change (capture, collapse); 0 = at the next check
			-- After a recompute that was not drawn (the line moved less than redrawMove), the
			-- next recompute waits this long instead of the next check (owner's dcs.log
			-- 2026-12-02: front line 20 ms a check, recomputed every minute); 0 = every check (old).
			recheckSeconds = 180,
			largeChange = 2000, -- a line that moved this far (m), a capture or a collapse
			-- The line is a picture of the live line groups of each front.
			unitDepth = 14000, -- reinforcements farther than this from the line position are not on the line yet (m)
			baseMargin = 2000, -- line groups count anywhere between the two bases, and this far beyond them (m)
			unitSigma = 2500, -- how far sideways one group shapes its side's edge (m)
			step = 2500, -- one sample across the front every this many metres
			flank = 5000, -- the line runs this far past the outermost groups (m)
			minHalfWidth = 8000, -- and at least this far either side of the centre (m)
			minGap = 500, -- the two edges are never closer than this (m)
			emptyGap = 2500, -- gap assumed where one side has no live group (m)
			smoothPasses = 2,
			-- map_drawing_overhaul.md F1 to F4. "band": one outline per front (default);
			-- "quads": a filled strip of quadPoints - 1 quads per front; "lines": the old
			-- three polylines (maxSegments line marks together).
			style = "edges",
			-- "edges" (default): the border between the sides, drawn as one smooth blue edge and
			-- one smooth red edge across all the fronts (rc_frontline F.edges).
			edgeGap = 3000, -- the blue and red edges run this far apart, either side of the border (m)
			edgeSoftness = 6000, -- how smoothly the border bends between groups and bases (m)
			-- A base counts baseReach m nearer than a group, and at most edgeCrowd groups pull the
			-- border together, so it stays in front of every base however many enemies stand there.
			baseReach = 6000,
			edgeCrowd = 2,
			edgeReach = 45000, -- drawn only where both sides have a base or line group this close (m)
			edgeMargin = 25000, -- the grid covers the fronts' bases and groups grown by this (m)
			edgeMinLength = 6000, -- shorter edge pieces are not drawn (m)
			gridStep = 2500, -- grid spacing (m)...
			gridMaxCells = 3500, -- ...made coarser until the grid has at most this many points
			resampleStep = 1500, -- points along an edge every this many metres...
			edgePoints = 70, -- ...but at most this many per edge
			edgeWidth = 250, -- each edge is a thin outline ribbon this wide (m); 0 = a zero-area shape (unchecked)
			bandPoints = 60, -- points per edge of a band
			bandFill = false, -- fill the band (DCS may fill a concave shape wrongly: check first)
			quadPoints = 21,
			redrawMove = 1500, -- F2: redraw only when a point of the line moved this far (m)
			arrows = true, -- F3: an attack arrow per front for the attacking side only
			arrowLength = 9000, -- (m)
			maxSegments = 330, -- line marks for the three lines together ("lines" style)
			ticks = false, -- F4: FLOT ticks
			tickEvery = 4, -- a FLOT tick every this many segments
			tickLength = 1800,
			skipWater = true, -- do not draw over open sea
		},
		baseRadius = 3000, -- used when a base has no capture radius (carriers, off-map)
		airfieldLabels = false, -- DCS already prints airfield names; ours would overlap
		carrierMoveThreshold = 1500, -- redraw a carrier marker after it moved this far (m)
	},

	-- Ground-controlled intercepts (rc_gci; owner: smarter AI by doctrine, after the
	-- Breakwater A2A script). Each side's CAP flights commit on enemy aircraft that
	-- the side's own radars see (ground radars within their range and over the radar
	-- horizon, airborne AEW&C, and for autonomous doctrines the fighters' own radar).
	-- A committed flight is taken over through MOOSE (FLIGHTGROUP:EngageTarget pauses
	-- its CAP), vectored onto a collision course every revector seconds by GCI
	-- doctrines until the hand-off range or its own radar contact, may fly a doctrine
	-- maneuver first, and goes back to its CAP when the fight is over (the engage
	-- task is cancelled; MOOSE unpauses the CAP). How each side fights: the
	-- personality's `tactics` (rc_personality).
	gci = {
		enabled = true,
		tickSeconds = 10,
		minRadarRange = 20000, -- ground sites with less detection range give no picture
		radarHeight = 15, -- antenna height of a ground radar (m) for the radar horizon
		awacsRangeKm = 370, -- AEW&C detection range
		awacsHeight = 9000,
		fighterRadarNm = 40, -- own radar of a CAP flight (autonomous doctrines commit on it)
		vectorSpeedKts = 480,
		maxPerContact = 1, -- flights committed on one enemy group (2 when it has 3+ aircraft)
		massPerContact = 3, -- the same with `massCommit` doctrines
		pairSeconds = 60, -- flights committed on one contact within this pair up (bracket, split)
		breakFactor = 1.6, -- disengage when the target is farther than commit range x this
		maxEngageSeconds = 900, -- then the flight goes back to its CAP
		recommitSeconds = 180, -- a flight back on its CAP commits again after this
		homeNm = 25, -- `underSams` doctrines: an intercept this close to the CAP station is allowed too
		legSeconds = { 30, 60 }, -- maneuver legs, flown weapons hold
		lowFt = { 1000, 3000 }, -- LOW maneuver, above the ground
		bracketAngle = 45, splitAngle = 45,
		humanError = { trackDeg = 2, commitShare = 0.10 }, -- x the doctrine's humanError
		-- Lone-player guard (rc_gci, rc_air; owner 2026-12-17, on for every mission): a
		-- player flying alone (no other player of their side within aloneNm) over their own
		-- side's ground is not swarmed. At launch, a package aimed within launchNm of them
		-- brings fighters only while those near them, committed on them or headed there
		-- stay within `soft` aircraft (a fighter package is cut to a pair or waits; a
		-- strike's fighter escort is cut or stays home), and a hunter is a pair at most.
		-- GCI does not commit another flight on them past `soft` (the first flight
		-- always may, up to `hard`). Nobody holds fire: fighters already on their own
		-- mission fight as normal. radiusNm: what counts as near the player; holdMinutes:
		-- how long a fighter package held at its launch waits before it is dropped.
		loneGuard = { enabled = true, aloneNm = 20, ownTerritoryOnly = true, radiusNm = 20, launchNm = 30,
			soft = 2, hard = 4, holdMinutes = 20 },
	},
	-- Operations (rc_ops; owner, after Foothold's director): each side's main effort is
	-- fought as a series of operations of one type. The type is drawn from the
	-- doctrine's weights, what the target offers and what worked before (learning,
	-- saved). It reweights the launch order around the target (roles), may hold the
	-- strikers until their SEAD and CAP fly (gate), may open with a feint at another
	-- base, and is reassessed every reassessSeconds: bad losses, a reinforced target or
	-- players moving to another front redirect it once (after two confirmations).
	operations = {
		enabled = true,
		minutes = 75, -- an operation is judged and a new type drawn after this (x holdFactor)
		partialDrop = 0.15, -- the target base lost this much strength: a partial success
		learnHalfLifeHours = 6,
		learnRange = { 0.75, 1.35 }, -- weight factor from the type's record
		repeatPenalty = { success = 0.15, partial = 0.3, failure = 0.6 }, -- per recent repeat
		history = 4,
		-- Task weight factors per operation type, for packages within
		-- commander.human.focusRadius of the operation's target.
		roles = {
			suppression = { SEAD = 1.8, DEAD = 1.8, TARCAP = 1.2, OCA_RUNWAY = 1.0, CAS = 0.6, BAI = 0.7, STRIKE = 0.8 },
			isolation = { OCA_RUNWAY = 1.9, OCA_AIRCRAFT = 1.6, STRIKE = 1.4, BAI = 1.3, INTERDICT = 1.4, DEAD = 1.1,
				SEAD = 1.1, CAS = 0.6 },
			air_assault = { CAS = 1.8, BAI = 1.5, ARMED_RECON = 1.4, AIR_ASSAULT = 1.6, SEAD = 1.0, DEAD = 0.9,
				STRIKE = 0.7 },
			ground_push = { CAS = 1.5, BAI = 1.4, ARMED_RECON = 1.2, DEAD = 1.0, STRIKE = 0.8 },
			counterattack = { CAS = 1.8, BAI = 1.6, TARCAP = 1.3, AIR_ASSAULT = 1.4 },
			probe = { CAS = 0.9, BAI = 0.9, STRIKE = 0.8, DEAD = 0.8 },
		},
		groundPushArtillery = 1.3, -- artillery fire rate at the target's front during a ground push
		-- Gate: strikers (CAS, BAI, strike, OCA, armed recon, air assault, interdiction)
		-- near the target wait until a SEAD/DEAD flight of the side is airborne within
		-- gateSamNm of the target (while an enemy radar SAM covers it) and a CAP of the
		-- side flies within gateCapNm (while enemy fighters are within gateThreatNm).
		gateSamNm = 45, gateCapNm = 120, gateThreatNm = 80,
		gateMaxHoldSeconds = 600, -- then they go anyway
		gateCheckSeconds = 30,
		-- Feint: with at least feintMinPlayers people on the server, the doctrine's
		-- feintChance: packages at another enemy base (2+ links away) launch first and
		-- the attack packages at the target wait feintDelay seconds.
		feintMinPlayers = 4, feintDelay = { 180, 420 }, feintHops = 2,
		reassessSeconds = 90, reassessMinAge = 180, confirmations = 2,
		badFightRisk = 0.5, -- loss memory risk at the target area that counts as a bad fight
		reinforced = 0.2, -- the target base gained this share of strength
		redirectRatio = 0.9, -- the alternative must score at least this share of the current target
	},

	-- Owner decisions on places where Retribution's dev source is broken or one-sided
	-- (docs/retribution-notes.md, section 1). Read by the commander port (Phase 4/5).
	fixes = {
		convoyInterdiction = true, -- D1: plan against the ENEMY's convoys and cargo ships
		ammoDepotStrikes = true, -- D2: enemy deployable / own capacity > 1.5
		tankerEscorts = true, -- D3: packages that asked for a tanker get one when far from base
		battleImpactOwnStance = true, -- D6: each side is judged by its own stance
	},
}

-- Parked aircraft (rc_parked; owner 2026-11-29: bought aircraft "waiting uncontrolled or
-- alert 5 at their airfields so they are bombable by players like in real life ...
-- dont overcrowd airfields ... limit blue to 4 planes favoring long range bombers red
-- should do the same but have a larger limit"). A few of each side's own squadron
-- aircraft stand on free parking spots of their home airfield. Destroyed, the squadron
-- loses the aircraft and the other side gets rewardShare of its price; the player gets
-- its real-world value in the stats. The enemy commander plans OCA/aircraft strikes on
-- them. They are not flights: the AI aircraft budget (balance stages) never counts them.
-- NOT TESTED IN DCS yet (stubbed tests only): whether DCS's dynamic spawn keeps players
-- off a spot that has a static aircraft on it, static aircraft liveries and headings,
-- and the uncontrolled kind.
RC.config.parked = {
	enabled = true,
	-- "static": static aircraft (cheap: no AI, no sensors). "uncontrolled": real
	-- uncontrolled one-ship groups from the squadron's template, at most
	-- uncontrolledMax per side (the rest statics); they never start up (no alert-5
	-- scramble yet) and cost more than statics (owner: "be careful for performance").
	kind = "static",
	uncontrolledMax = { blue = 0, red = 2 },
	-- Per field (owner 2026-11-29: "the limits should be blue 4 per field and red 12 per
	-- field"), wrecks included (they keep the spot). The room kept for players below
	-- still applies: a field of 20 airplane spots takes at most 7, small fields none.
	maxPerAirfield = { blue = 4, red = 12 },
	limits = { blue = 0, red = 0 }, -- campaign-wide cap per side; 0 = none (per field only)
	-- Order of preference (DCS types): long-range bombers, then strike aircraft. Others
	-- follow by mission range (strike-capable first). The first largeTypes need a big
	-- open spot (largeTerminals, clearanceLarge); `large` adds more.
	preferTypes = { "B-52H", "B-1B", "Tu-160", "Tu-95MS", "Tu-142", "Tu-22M3", "H-6J", "Su-34", "Su-24M",
		"F-15ESE", "Tornado IDS", "Tornado GR4", "F-111F", "Su-24MR", "MiG-27K", "A-6E" },
	largeTypes = 7,
	large = { ["KC-135"] = true, ["KC135MPRS"] = true, ["E-3A"] = true, ["A-50"] = true, ["IL-76MD"] = true,
		["IL-78M"] = true, ["C-130"] = true, ["C-17A"] = true, ["KJ-2000"] = true },
	excludeTypes = {}, -- DCS types never parked
	excludeTasks = { AEWC = true, REFUELING = true, RECOVERY = true }, -- few and always needed
	-- Placed only while the squadron keeps this many more on the ground. A parked one a
	-- flight needs is removed (not lost) when the flight takes off, so this only keeps
	-- statics from coming and going; 1 lets a bomber squadron of 2 show one.
	keepFlyable = 1,
	-- Room for players: a field gets one only while, after it, reserveSpots and
	-- reserveShare of its spots are still free (so small fields get none). Spots: DCS
	-- Term_Type (AIRBASE.TerminalType): 68 shelter, 72 open medium, 100 small fighter,
	-- 104 open big; never 16 (runway) or 40 (helicopters).
	reserveSpots = 6,
	reserveShare = 0.6,
	terminals = { [68] = true, [72] = true, [100] = true, [104] = true },
	largeTerminals = { [104] = true },
	clearance = 15, -- metres to the next spot centre
	clearanceLarge = 40,
	rewardShare = 0.5, -- of the aircraft's Retribution price, to the side that destroyed it
	wreckHours = 6, -- a wreck keeps its spot (and comes back after a restart) this long
	refillMinutes = 120, -- a field that lost one gets no new one for this long
	messages = true, -- a line to both sides when one is destroyed
	checkSeconds = 120, -- (was 60: a new parked aircraft can come a minute later)
	firstCheckSeconds = 120,
	placePerTick = 2, -- per side per check (spreads the spawns)
	-- Seconds between two placements of one check (blue and red take turns), so each static
	-- is added in its own frame; 0 = all in the check's frame (old). Owner's dcs.log
	-- 2026-12-02: 2 to 4 statics added in one frame, then ANTIFREEZE.
	placeGapSeconds = 1.5,
	-- A field with no free spot for a squadron is looked at again after this long, not at
	-- every check (owner's dcs.log 2026-12-02: parked 12.5 ms a check, up to 43; each look
	-- reads the field's parking from DCS); a spot freed by one of ours clears it. 0 = every check (old).
	retrySeconds = 300,
	layoutCache = true, -- a field's spots and their room are read once per mission (false = every look, old)
	-- A parked aircraft that did not spawn (owner's dcs.log 2026-12-23: the same spot was
	-- tried at every check, 36 failures in 50 minutes): its spot is not picked again for
	-- badSpotSeconds, and a squadron that failed failLimit times in a row rests for
	-- failPauseSeconds. The log names the reason, the type, the country and the spot.
	badSpotSeconds = 3600,
	failLimit = 3,
	failPauseSeconds = 1800,
}

-- Player direction (rc_direction; owner 2026-12-30: calls and top targets).
RC.config.direction = {
	enabled = true,
	joinCall = true, -- main effort and top targets for a player who enters an aircraft
	joinDelaySeconds = 15,
	joinRepeatSeconds = 900, -- the same main effort is not told to a player again within this
	changeCall = true, -- the side is told when its main effort moves
	settleSeconds = 30, -- ...once it has stayed there this long
	messageSeconds = 25,
	checkSeconds = 10,
	-- Top targets: numbered on the side's own map.
	targets = 3,
	pickSeconds = 60, -- an open number is looked at this often
	doneShare = 0.2, -- a target is done when this share of it or less is left
	nearMeters = 25000, -- a target this far from the main effort's base counts half
	ownBaseFactor = 1.5, -- belongs to that base
	samFactor = 0.4, -- under a live radar SAM
	sameKindFactor = 0.4, -- per number that already is the same kind
	weights = { armour = 1, ammo = 1, fuel = 0.9, factory = 0.8, commandcenter = 0.8, power = 0.7, comms = 0.7,
		ware = 0.7, warehouse = 0.7, oil = 0.7, derrick = 0.6, other = 0.4 },
	armourOffset = { 800, 1850 }, -- an armour group's circle is this far off (m): units are never shown
	armourRadius = 3000,
	siteMargin = 250, -- a strike site's circle is this much wider than its ring (m)
	look = { ring = { 0.55, 0.00, 0.75, 1 }, fill = { 0.55, 0.00, 0.75, 0.10 }, text = { 1, 1, 1, 1 },
		back = { 0.45, 0.00, 0.65, 0.85 }, fontSize = 16 },
}

-- Convoys as objectives (owner, 2026-12-02: "make one big 10-15 vehicle convoy and have
-- it as a sort of objective like the foothold supply, attack, and artillery convoys";
-- "replace, default, 1 hour cooldown, default, attack and arty"). rc_ground sends and
-- drives them, rc_convoyops tells both sides: a departure call and a live F10 mark for
-- the sender, an intel call and a last-known mark (off by `marks.offset` m, refreshed
-- every `marks.enemySeconds`) for the other side, a reward (campaign budget) for the
-- side that destroys one. Times are seconds of mission time.
RC.config.convoyOps = {
	enabled = true,
	messages = true, -- departure, intel and outcome calls (false: marks only)
	messageSeconds = 20,
	updateSeconds = 20, -- how often the marks are looked at
	marks = { own = true, ownSeconds = 60, enemy = true, enemySeconds = 300, offset = { 800, 1850 } },
	-- One big supply convoy per side in place of the small backline runs: one at a time,
	-- to the base that needs it most, carrying a full load and the vehicles bought for it.
	supply = {
		enabled = true,
		vehicles = { 10, 15 }, -- trucks and escorts in the column
		escorts = 2, -- faction AAA / SHORAD in the column (at most a third of it)
		everySeconds = 3600, -- per side, from one departure to the next
		firstSeconds = 300, -- the first one, after the mission starts
		-- Bought vehicles do not wait for the next big convoy: they go in a small one of their
		-- own (vehiclesApart), the next one at least vehiclesEvery seconds later, also while
		-- one is on the road (0: never). vehiclesExtra: convoys a side may have on the road
		-- for them over logistics.maxConvoysPerSide.
		vehiclesApart = true, vehiclesEvery = 300, vehiclesExtra = 2,
		arrivalStrength = 0.1, -- base strength added on arrival (on top of the supplies)
		reward = 40, -- budget for the side that destroys it
	},
	-- The base's own reserve line vehicles drive the road to the enemy base of their
	-- front and try to take it (the usual capture rule).
	attack = {
		enabled = true,
		vehicles = { 8, 12 },
		minVehicles = 4, -- fewer in reserve: none goes
		maxShare = 0.5, -- of the base's reserve line vehicles
		everySeconds = 5400,
		firstSeconds = 1200,
		retrySeconds = 600, -- nothing could go: look again after
		timeoutSeconds = 7200, -- not there and not taken by then: called back
		reward = 50,
	},
	-- The base's reserve guns drive up behind the line, shell what they reach at the
	-- enemy base and its front for stationSeconds, and drive home.
	artillery = {
		enabled = true,
		vehicles = { 4, 6 },
		minVehicles = 2,
		maxShare = 0.75,
		everySeconds = 3600,
		firstSeconds = 900,
		retrySeconds = 600,
		behindLine = 4000, -- m short of the line on its road
		stationRadius = 500,
		driveSeconds = 3600, -- not at its station by then: fires from where it is
		stationSeconds = 1800,
		fireSeconds = 120, -- one fire mission per this
		rangeMeters = 20000,
		timeoutSeconds = 7200,
		reward = 30,
	},
}

RC.colors = {
	blue = { 0.10, 0.35, 0.95, 1 },
	red = { 0.90, 0.12, 0.12, 1 },
	neutral = { 0.55, 0.55, 0.55, 1 },
	blueFill = { 0.10, 0.35, 0.95, 0.12 },
	redFill = { 0.90, 0.12, 0.12, 0.12 },
	neutralFill = { 0.55, 0.55, 0.55, 0.10 },
	contested = { 0.62, 0.15, 0.85, 1 }, -- a base with ground units of both sides inside (purple)
	contestedFill = { 0.62, 0.15, 0.85, 0.22 },
	destroyed = { 0.75, 0.05, 0.05, 1 },
	flot = { 0.45, 0.02, 0.02, 1 },
	frontBlue = { 0.05, 0.30, 1.00, 1 },
	frontRed = { 0.95, 0.08, 0.08, 1 },
	route = { 0.20, 0.20, 0.20, 0.65 },
	lane = { 0.10, 0.30, 0.45, 0.65 },
	none = { 0, 0, 0, 0 },
	textBack = { 1, 1, 1, 0.35 },
	-- Strike targets: amber, which nothing else on the F10 map uses.
	target = { 1.0, 0.72, 0.0, 1 },
	targetFill = { 1.0, 0.72, 0.0, 0.12 },
	plate = { 1.0, 0.72, 0.0, 0.85 },
	plateDamaged = { 0.95, 0.50, 0.10, 0.85 },
	plateDead = { 0.55, 0.55, 0.55, 0.70 },
	pictogram = { 0.08, 0.08, 0.08, 0.9 },
	siteDead = { 0.45, 0.45, 0.45, 0.9 },
	labelBack = { 1, 1, 1, 0.55 },
	frontBand = { 0.45, 0.02, 0.02, 0.18 }, -- fill of a front band / quad strip
	flash = { 1.0, 0.9, 0.1, 1 }, -- B3: the other colour of a flashing contested base
}

local function merge(dst, src)
	for k, v in pairs(src) do
		if type(v) == "table" and type(dst[k]) == "table" then
			merge(dst[k], v)
		else
			dst[k] = v
		end
	end
end

-- The campaign's own settings (its yaml's `retrocampaign_runtime`, written into the data
-- as meta.runtimeConfig by the converter), then the server admin's RetroCampaignConfig,
-- which wins over both.
local campaignConfig = type(RetroCampaignData) == "table" and type(RetroCampaignData.meta) == "table"
	and RetroCampaignData.meta.runtimeConfig
if type(campaignConfig) == "table" then
	merge(RC.config, campaignConfig)
end
if type(RetroCampaignConfig) == "table" then
	merge(RC.config, RetroCampaignConfig)
end
