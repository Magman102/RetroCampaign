# Balance review: from supply chains to sorties (proposal)

Status: **implemented (2026-11-28), with one change by the owner first**: "move away from the 6 hour turn ... the campaign should be dynamic at all times, with the commanders intelligently deciding what to buy, where and how to use it at all times". So B2 became the whole economy on a clock; the turn is gone, and the 6 h are only the mission restart. Owner decisions 1-5 were taken as proposed (restock needs fuel and a runway at the base; friendly AI steps back; medium default, one setting; runtime config). See section 8 for what was built and measured. Stub only; nothing has run in DCS.

Owner's request (2026-11-28): "i want the balance checked. from the supply chains and their timing all the way up to restocking planes and commanders sending them out. make sure that each part can be influenced by player action small or large, and balances with player count. Foothold had a good easy medium hard setting in its foothold config based of playercount".

Foothold was read for ideas only: `Foothold Config.lua` in `Foothold_SI_extended_6.4.8_Coldwar.miz`, and `zoneCommanderv2.lua`. No code is copied.

---

## 1. The chain as it is built

| Link | Module | When it runs | What a player can do to it today |
|---|---|---|---|
| Income | `rc_theater.income`, `rc_economy` | once per turn (`turnMinutes` = **360 min**) | kill income buildings (each one is worth its Retribution reward); capture bases |
| Fuel and ammo production | `rc_logistics.turn` | once per turn | kill fuel depots, oil sites, derricks, factories |
| Supply to the front | convoys (`rc_ground`), supply flights, the simulated rear (`rearFlow`, every 10 min) | convoys every 40 min (routine) or below 85 % supply | kill trucks (a convoy delivers its surviving share), cut bridges (2 turns), shoot down transports |
| Front strength | `rc_theater.supplyFactor` | live | a base below 50 % supply fields 60 % of its units; below 25 %, 30 % |
| Ground purchases | `rc_procurement` | once per turn, delivered the next turn | kill factories (a base with no factory on its road chain cannot recruit) |
| Aircraft purchases | `rc_procurement.purchaseAircraft` | once per turn, delivered the next turn | **nothing in practice, see F1** |
| Sorties | `rc_commander`, `rc_air` | replans every 10 to 15 min | shoot aircraft down; strike airfield fuel and ammo (a flight needs both at its base, `L.canFly`); crater runways |
| Air reactions to players | `commander.pressure`, `hunter`, `memory`, `posture` | every 1 to 2 min | fly near enemy bases (extra CAP); a killing spree (a hunter pair); costly areas (escorts); heavy losses (CONSERVE halves attacks) |
| Player-count scaling | `scaling`, `rc_air` | every minute | the number of players online scales **only the AI air slot caps** |

---

## 2. What the stub measured

**How.** A scratch probe ran the stubbed world for 24 h of campaign time (4 turns) on Falcon and Black Sea. It ran each of seven situations:
- an empty server;
- a small strike: 2 production buildings;
- a big strike: every production building of red;
- 10 red aircraft lost;
- 1, 4 and 12 blue players online.

The stub has no real combat. The aircraft losses were made by lowering the squadron counts.

| Falcon, red side | empty | small strike | big strike | 10 aircraft lost | 1 player | 4 players | 12 players |
|---|---|---|---|---|---|---|---|
| income per turn | 525 | 521 | **209** | 525 | 525 | 525 | 525 |
| fuel / ammo made per turn | 9450 / 800 | 9150 / 800 | 1050 / **1400** | 9450 / 800 | same | same | same |
| front supply | 92 % | 92 % | **97 %** | 92 % | 92 % | 92 % | 92 % |
| aircraft at the end (start 105) | 105 | 105 | 105 | **95** | 105 | 105 | 105 |
| aircraft bought in 4 turns | 0 | 0 | 0 | **0** | 0 | 0 | 0 |
| budget after 4 turns | 538 | 546 | 676 | 577 | 550 | 541 | 540 |
| red AI sorties / attack sorties | 45 / 2 | 46 / 4 | 45 / 2 | 43 / 3 | 72 / 15 | 95 / 29 | **93 / 28** |
| blue AI attack sorties | 8 | 8 | 8 | 8 | 31 | 33 | 29 |

Black Sea showed the same patterns:
- nothing bought in the air;
- red's front supply went **up** after the big strike, from 25 % to 61 %;
- red's sorties went from 103 with 4 players to only 107 with 12.

---

## 3. Findings, most important first

**F1. Lost aircraft are never replaced, so money has no use.**
- Procurement buys aircraft only for a "request": a mission the planner could not fill. That is Retribution's rule.
- Squadrons start full. After 10 losses red still had 95 aircraft, so no mission went unfilled, nothing was requested, and nothing was bought.
- Every side's budget only grew. Falcon blue went from 1054 to 1465 in a day; Black Sea blue from 901 to 1825.
- For players this means:
  - a kill is permanent attrition, but it is not felt until a whole task runs dry;
  - striking income has no visible effect, because the enemy was not spending the money anyway.

**F2. Destroying all of a side's producers makes its supply better.**
- A side with no producer of fuel or ammo gets `airbaseTrickle` at every airfield: 150 fuel and 200 ammo per turn each.
- For red on Falcon that is more ammo (1400 per turn) than its factories made (800).
- With no factory left, red also stops buying vehicles. Fewer vehicles use less, so its front supply rose from 92 % to 97 %. On Black Sea it rose from 25 % to 61 %.
- The biggest economic strike a group can fly helps the enemy's front.

**F3. Small actions barely register, and all of them wait for the 6 h turn.**
- Killing 2 production buildings cost red under 1 % of its income and 3 % of its fuel.
- Income, production, purchases and deliveries all happen at the turn, 6 h apart. A 2 to 4 h session usually sees one turn, or none.
- So what players did shows up mostly after they have logged off.
- The live links already react within minutes, and they work: convoy kills, supply flights, fuel and ammo at an airfield, losses feeding CONSERVE, pressure CAP, hunters.

**F4. Player-count scaling touches only the AI air caps, and it stops at 5 players.**
- The enemy air factor follows three steps:
  - x1.0 with 1 to 3 people on the server;
  - then +0.1 per enemy player, capped at x1.5;
  - x0.5 on an empty server.
- 4 players and 12 players face almost the same red air war: 95 and 93 sorties.
- Economy, production, convoys, repairs, the ground war and SAM re-siting do not scale at all.
- Every player counts, including transport and helicopter pilots. Foothold leaves out types that cannot fight air-to-air when it scales enemy CAP.

**F5. Friendly AI does not step back when players join.**
- Blue's AI flew 31 attack sorties with 1 player and 29 with 12. Foothold does the opposite: the fewer players, the more AI support.
- A full server has its targets taken by AI.
- A lone player gets no more help than a full server.

**F6. Blue on Falcon buys nothing at all.** In 4 turns blue bought 0 ground units and 0 aircraft while its budget grew. Its front sat at 23 % supply on 200 ammo per turn from the airfield trickle; blue has no ammunition factory. The cause isn't found yet. The likely one: the front-line capacity counts ammo depots only while they are stocked, so blue's fronts count as full. To check before anything else is tuned.

**What already works and should stay.**
- Convoys deliver only what survives.
- Each commander remembers its costly roads and areas.
- Airfield fuel and ammo limit sorties.
- Heavy losses put a side into CONSERVE.
- Player pressure brings CAP; hunters go after kill sprees.
- The losing-side income boost.
- The empty-server slowdown.

---

## 4. Proposal

### B1. Restock: losses are replaced from the budget, over hours, not turns
- Every `restock.checkMinutes` (30), a side refills squadrons below their starting strength. The priority goes to:
  - squadrons serving the main effort and the defensive priority;
  - the tasks it is short of;
  - the squadrons that lost the most.
- It buys at the Retribution price and stops when the money runs out. Retribution's request rule stays as well.
- A bought aircraft arrives after `restock.deliveryMinutes`: 90 by default, scaled by difficulty (B5).
- The base it arrives at must have fuel. A base with a cratered runway, or at 0 fuel, gets nothing until it is repaired.
- **What players can do:**
  - small: every kill costs the enemy money and an aircraft for at least 90 min;
  - large: striking income or the receiving airfield delays the replacements, or stops them.

### B2. Income and production as they go, not once a turn
- Income and fuel/ammo production are paid every `economy.tickMinutes` (30), at 1/12 of the turn rate.
- The 6 h turn stays for what Retribution does per turn: stances, strength recovery, pilot replenishment and the per-turn log.
- **What players can do:** a strike shows in the next 30 min. The F10 status page can show the enemy's income going down.

### B3. Fix the trickle
- `airbaseTrickle` becomes a floor, not an addition: an airfield with no producer behind it is topped up to `trickle` (30 %) of its target, and never gets more than a factory would have made.
- Killing the last factory then lowers supply, as it should.
- A side with no factory still cannot recruit ground units. That stays, as in Retribution.

### B4. Player-count stages instead of one ramp, for both sides
Our own tables, with the same shape as Foothold's stages. Counts are *active* players: transport aircraft are left out of the fighter count, and helicopters are left out of the CAP count.

| Enemy players | Enemy attack slots | Enemy CAP slots | Enemy aircraft in the air | Friendly AI attack slots |
|---|---|---|---|---|
| 0 | 1 | 1 | 8 | 1 |
| 1 | 2 | 1 | 12 | 4 |
| 2-3 | 3 | 2 | 16 | 4 |
| 4-5 | 4 | 2 | 24 | 3 |
| 6-9 | 6 | 3 | 32 | 2 |
| 10-15 | 8 | 4 | 40 | 1 |
| 16+ | 10 | 5 | 48 | 1 |

These are the *medium* numbers.
- **Friendly AI attack slots go down as own players join.** This keeps targets for players and gives a lone player help.
- Above 4 players, the enemy also gets:
  - more ground reinforcements: procurement's front reserve +5 % per step;
  - faster SAM re-siting.
- So a big group meets a stronger war on the ground too, not only in the air.

### B5. Easy / medium / hard
One setting, `difficulty = "medium"`, picks a column. Each line can be set on its own.

| | easy | medium | hard |
|---|---|---|---|
| player-count table (B4) | 75 % of medium | as above | 130 % of medium |
| enemy income | x0.8 | x1.0 | x1.2 |
| enemy restock delivery (B1) | 150 min | 90 min | 60 min |
| enemy repairs (runway, SAM re-site, FOB rebuild) | x1.5 time | x1.0 | x0.75 |
| enemy convoy interval | x1.25 | x1.0 | x0.8 |
| extra enemy repair time with fewer than 2 own players | +25 % | +10 % | 0 |
| friendly AI support with 0-1 players | x1.5 | x1.0 | x0.75 |

The losing-side boost, the empty-server slowdown and every per-feature switch stay as they are.

### B6. Make it visible: a balance line in the log, and on F10
- **Every hour, one log line per side:**
  - income;
  - fuel and ammo made and used;
  - aircraft lost, bought and arriving;
  - sorties flown;
  - the player stage and difficulty in use.

  You can then judge real runs, not only the stub.
- **On the F10 status page:**
  - "Enemy income: down 18 % since the start of this session";
  - "Enemy replacements: 4 aircraft due in 1 h 10 min".

  Players see what their strikes did.

---

## 5. Order, if approved

1. F6 (blue buys nothing on Falcon) and B3 (trickle): bugs first, small.
2. B1 restock, then B2 income and production as they go.
3. B4 player-count stages, then B5 difficulty.
4. B6 telemetry. Then the probe runs again on 3 campaigns at most, and the release notes get a balance table.

## 6. Owner decisions

1. B1: should restock pull from the budget only, or also need the receiving base to have fuel? (Proposed: both.)
2. B2: income and production every 30 min with the 6 h turn kept for the rest. Is that OK?
3. B4: should friendly AI step back as players join? Are the stage numbers OK as a start?
4. B5: what should the default difficulty be, and should it be settable per side (blue easy, red hard)?
5. Should these settings live in the converter (chosen at conversion) or only in the runtime config? (Proposed: runtime config, so a refresh changes them.)

## 7. Not verified

- Everything comes from the stub, which has no real combat. In DCS, sorties are cut by fuel, losses and MOOSE's own limits, which the stub doesn't model.
- Aircraft losses in the probe were made by lowering squadron counts, not by shooting anything down.
- F6's cause isn't found yet.
- The B4 and B5 numbers are a starting point. They need a DCS session with 1, 4 and 8+ players to tune.

---

## 8. What was built (2026-11-28)

**The clock (no turns).** `rc_economy` runs every 5 min of campaign time:
- income and fuel/ammo production at Retribution's per-turn rates, per 6 h;
- strength recovery and pilots, at the same rates;
- deliveries and repairs, as each one is due.

The battle impact and new formations run every 30 min, each step scaled to the time since the last one. Purchases run every 10 min. Each side writes a balance line every hour.

The commander gets a free stance pass every hour (`commander.stances.freePassMinutes`) instead of at a turn. The 6 h remain only as `restart.hours`.

Older saves keep working:
- a runway repair counted in turns becomes "now + 4 h";
- a bridge cut by turn counts from the load;
- aircraft on order without a time are due after the delivery time.

**Purchases (`rc_procurement.tick`), in this order:**
1. **Runway repairs**, the bases with the most aircraft first. A repair takes 4 h, x the repair factor.
2. **Bought supplies** for front bases below 50 %.
   - The commander's priority bases come first.
   - A load is delivered after 60 min to the base that supplies that front, so convoys still carry it and players can cut them off. What that base can already spare counts against the purchase.
   - Ammo costs 0.5 and fuel 0.1 per tonne, from at most half of the budget.
3. **Ground units**, under Retribution's share and rules.
   - The commander's priority comes first, plus the difficulty's reserve for a big group.
   - A front base below 40 % supply gets no new vehicles, because they would stand idle.
   - Vehicles leave their rear base after 60 min.
4. **Aircraft:**
   - first the commander's requests, as before;
   - then **restock (B1)**: squadrons below their starting strength, scored by the share missing x the tasks requested x the base priority x how badly the squadron was hit.
   - Aircraft are bought a pair at a time and arrive after 90 min (x the delivery factor), at a base with fuel and, for planes, an intact runway. Until then they wait.
   - On arrival, `RC.air.reinforce` adds whole MOOSE asset groups (`AIRWING:AddAssetToSquadron`). Before this, a delivery to a squadron that was already flying never reached MOOSE at all.
5. **Transport stock.**

**The ration fix (B3).** Only a side whose campaign *has no* producer of a resource gets the airfield ration. Destroying a side's last factory no longer earns it one.

**Stages and difficulty (B4/B5).** `rc_balance` with `balance` in the config:
- the stage and support tables from section 4;
- easy / medium / hard;
- `playerSide = "blue"`, or `"both"` for PvP.

Active players are counted every minute, with the existing rise and drop delays. Transport aircraft on `balance.ignoreTypes` are not counted.

The AI side's income, production, delivery, repair and convoy times follow the preset. While fewer than 2 players are on, its repairs take longer: +10 % at medium. The old ramp (x1.0 to x1.5) is gone.

**Visible (B6):**
- the hourly `balance <side>:` log line;
- on the F10 status page:
  - the campaign time;
  - "Enemy income: n per 6 h (-n % this session)";
  - "Replacement aircraft: enemy n, the first in h:mm; ours ...";
  - the AI air caps and the difficulty.

### Measured again (Falcon, stub, 24 h)

| | before | after |
|---|---|---|
| red aircraft after 10 lost | 95, never replaced | back to 105 within 6 h |
| blue front supply (it had money and nothing to buy) | 49 % to 23 % | 50 % to 84-89 %: it buys supplies |
| red sorties: empty / 1 / 4 / 12 blue players | 45 / 72 / 95 / 93 | 32 / 46 / 72 / 101 |
| blue AI attack sorties: 1 / 4 / 12 blue players | 31 / 33 / 29 | 16 / 16 / 8 |
| red vehicles bought after the big strike (income 525 to 209) | 0, but its money piled up unspent | 3, against 17 without the strike; it spends what it has left on supplies |

**Correction to section 2.** The first probe sampled each 6 h right after a turn had paid its production, so the supply levels it showed were the peaks. The trickle finding (F2) stands as a mechanism. "Red's front supply rose to 97 %" was partly that sampling.

**Still not verified:**
- In the stub, vehicles never move. Convoys are recalled as stuck, so red's front stays at its 30 % floor there.
- Whether bought supplies keep a real front supplied needs a DCS run.
- The stage numbers need sessions with 1, 4 and 8+ players.
