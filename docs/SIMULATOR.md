# The simulator: the mission script played outside DCS

`runtime/sim/simulate.py` runs the real runtime (`runtime/src`, or the one inside a .miz) against a simulated DCS and shows what it did: a report, and a map replay you can play, scrub and zoom. 90 mission minutes take about 10 seconds. It does not replace flying the mission; it shows how the script behaves before people do.

    .venv\Scripts\python.exe runtime\sim\simulate.py "C:\path\to\mission.miz"
    ... --compare 0,2,6,12 --seeds 4                        the same mission at four player counts
    ... --players 0:0,10:4,40:12/3                          minute:blue/red, players come and go
    ... --set "two waves=RC.config.ground.waves.count = 2"  a setting against the config as it is
    ... --runtime mission                                   the script in the .miz, not runtime\src

It writes `sim-out\<mission>\`: `report.md`, `replay.html` (one file, opens in any browser) and `runs.json`. A campaign folder in `out\` or a `RetroCampaign_Data.lua` works too. The runtime runs in lupa, a converter requirement.

## What is real and what is a model

The script is the real one, unchanged. It decides every spawn, route, front, capture, reinforcement, aircraft cap and unit cap.

The world is a model, after Live Theater's preview simulation and `runtime/tests/battle_sim.lua`:

| Part | How |
|---|---|
| Ground units | drive the routes the script set, a little slower than ordered; no traffic jams, terrain or DCS path finding |
| Ground fight | `battle_sim.lua`'s, matched to a server log, for every ground unit on the map |
| AI flights | taxi, fly out, attack or stay, come home; losses to SAMs and fighters are guesses |
| Players | join on a schedule and split the work: front, SAM sites, strikes, armour away from the front, air cover; each takes the next job on every sortie. They destroy something every 4 minutes or so, go home and rearm. SAMs and fighters shoot them down (a quarter as often as the AI, `playerRisk`); they are back 10 minutes later. `--focus fronts`: all of them over the fronts |
| Server speed | fitted to 27 readings of the owner's server, to about 4 %: the two hour playtest of 2026-12-30 (250 to 420 ground units awake) and LAG_TEST_3 (700). An aircraft costs more with more ground units awake |

Against the real Ramtha Line log of 2026-12-28 (an older version of the script): after 16 minutes the main front had 40 blue and 11 red vehicles, the model 32 and 14. After 35 minutes 10 blue and 61 red were lost, the model 27 and 84. So the shape is right and the model fights harder. Compare runs with each other; do not read a number as a forecast.

What a player's aircraft costs the server is not measured. It counts like an AI aircraft (`--model humanLoad=0.3` makes it lighter), which matters with many players.

The script budgets its work by the real clock, so two runs with the same seed are close but not identical. Use `--seeds 4` before believing a difference.

## What it checks

- **spawned away from a base**: front vehicles that did not start at a base, motorpool or FOB.
- **despawned**, **despawned at a capture**: living ground groups taken out of the mission. Not counted: supply trucks that arrived, squads that mounted up, and sites no player is near any more (accepted by the owner, 2026-12-28).
- **spawned in sight**, **spawned beside the enemy**: within 2.5 km of a player, 1 km of an enemy.
- **under 15 fps**, and **still growing over the unit cap** (units already out stay when the cap falls).
- **hot front left empty**: a side with nobody there or on the way for 10 minutes.
- **asleep**: a group with its AI off that has a route or an enemy near.
- Lua errors: exit code 1.

Each names the script's line, for example `rc_ground:1304`. A finding is a place to look, not proof of a bug.

## Files

`sim_api.lua` fills in what the test stubs leave out, `sim_world.lua` is the world, the checks and the recording, `replay.py` and `replay.html` make the page. `test_simulator.py` checks the simulator.
