# Our commander against Retribution's (2026-11-23)

**What was compared.**
- **Reference:** the owner's latest Retribution, 1.6.0 build 3340 (`Latest Ret`), commit `c9fb92b2e2dbcb0370fe3013ae0cbb01e323b49f` on [github.com/dcs-retribution/dcs-retribution](https://github.com/dcs-retribution/dcs-retribution). The packaged build has no Python source, so its `game/commander` (53 files) and `game/htn.py` were downloaded from GitHub at that commit.
- **The copy we ported from:** `dcs-retribution-dev`. It is **identical** to that commit for every commander file and for `htn.py`, so the port's reference is current.
- **What else changed in 3340:** compared with build 3339 (`dcs-retribution-update`), only these readable files changed: the bundled `Moose.lua`, the MooseAutolase plugin and the Airboss plugin. We do not load any of them.

**Method.** This was a code comparison: Retribution's task tree (`tasks/compound/nextaction.py` and the compound and primitive tasks under it) against `runtime/src/rc_commander.lua`. Both commanders were not run on the same theater for a number-by-number comparison. That still needs a headless Retribution run (plan-next Phase 3, item 1).

## Root tasks, in Retribution's order

| # | Retribution | Ours | Notes |
|---|---|---|---|
| 1 | TheaterSupport (AEW&C, tankers) | yes | AEW&C near the front with HAVCAP (owner); tanker stations by map mark (rc_support) |
| 2 | ProtectAirSpace (BARCAP) | yes, changed | CAP on demand (owner): one standing CAP per side and one per carrier; more only where enemy aircraft come within 60 NM |
| 3 | DefendBases (stances, CAS) | yes | |
| 4 | InterdictReinforcements: ConvoyInterdiction, **AntiShipping** | convoys yes; anti-shipping no | We have no cargo ships (no sea transport) |
| 5 | AttackBattlePositions: BAI, **PlanArmedRecon** | BAI yes; **armed recon ported now** | Over the first 2 non-fleet bases of the priority queue |
| 6 | CaptureBases: CaptureBase (breakthrough, elimination, aggressive, CAS, ammo depots), **PlanAirAssault** | CaptureBase yes; **air assault ported now** | Undefended enemy or neutral bases next to one of ours; a transport helicopter lands troops that take the base by the capture rule |
| 7 | AttackAirInfrastructure (OCA) | yes | |
| 8 | AttackBuildings (strike) | yes | |
| 9 | **AttackMotorpools** (BAI, STRIKE fallback) | **ported now** | Against RC's own motorpools (Retribution's are reserve-armour depots); flight sizes as Retribution's |
| 10 | AttackShips | yes | |
| 11 | DegradeIads (DEAD) | yes, changed | Rolled back from the front (owner); dark sites last |
| 12 | RecoverySupport | yes | |

## Package level

- **Escorts.** Retribution's ESCORT flies the package's waypoints. Ours had been a CAP over the target. It is now a real escort:
  - it takes off once the escorted flight is up and follows it (MOOSE `AUFTRAG:NewESCORT`);
  - it holds a CAP at the attackers' ingress point (owner: the escort's last waypoints are at the ingress point);
  - the attack flights fly through that point (`AUFTRAG:SetMissionIngressCoord`).
- **Departures the owner chose, still in place:**
  - at most one escort of each kind per package;
  - aircraft and package caps;
  - no route past a live SAM;
  - the live ATO counts as covered;
  - the commander rules from Foothold.

## Not done

- A headless number-by-number comparison of the two planners on the same theater.
- PlanAntiShipping (needs sea transport).
- INTERCEPTION as alert fighters: the hunters use `NewINTERCEPT`, the planner does not.
