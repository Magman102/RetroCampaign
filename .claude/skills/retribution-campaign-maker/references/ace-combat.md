# Ace Combat addon (any campaign)

An optional layer the RetroCampaign converter puts on top of a campaign: arcade-style
player weapons, an Ace Combat ammo counter, and a story briefing for each side. It is an
**addon**: any campaign can switch it on, a real-world one as much as a fiction one, and
Retribution ignores it (the keys start with `retrocampaign_`; the campaign loads and plays
in Retribution as a normal one). Example: `campaigns/ace_shattered_coast_2021` (Syria,
fiction, a Strangereal-style war).

Use it when the user asks for Ace Combat, arcade, "unlimited ammo", "infinite missiles", an
ammo counter, story/lore briefings, or a fiction campaign in that style. A real campaign
does not need a fiction story: the addon works with or without `story:`.

## What the converter does with it

Converter code: `converter/acecombat.py` (yaml, briefing), `runtime/acecombat/rc_acecombat.lua`
(players, AI ammo) and `rc_acecombat_ai.lua` (AI flights go home when out)
(the mission script, loaded after RetroCampaign.lua as `RetroCampaign_AceCombat.lua`).

- **Players:** DCS's "Unlimited weapons" mission option is forced on, so every player slot,
  dynamic slots included, keeps its pylons full. On top of it an Ace Combat magazine:
  - `MSL` air-to-air missiles, `SP` air-to-ground missiles / bombs / torpedoes (named after
    the first SP store), `RKT` rockets. The gun is unlimited and not counted.
  - Magazine = the stores on the jet x the loadout preset's multiplier (`MSL` at least
    `min_msl` when the jet has any air-to-air missile).
  - The counter every `counter_every_seconds` (5 min) when it changed since the pilot last
    saw it, never after each shot; `F10 > Ace Combat > Ammo counter` any time. No HIT /
    DESTROYED or other combat calls.
  - **Nothing is ever removed from an aircraft.** An empty magazine just shows 0; AMMO LOW
    (or MSL EMPTY) is said at once and every `low_reminder_seconds` (5 min) until the pilot
    lands at an own base (refill; take-off re-reads a rearmed loadout).
  - `F10 > Ace Combat > Loadout`: the presets (picked on the ground at an own base; kept for
    the pilot's next jets in that mission).
  - `F10 > Ace Combat > Messages`: the 5-minute counter and resupply messages switch off
    per pilot. AMMO LOW cannot be switched off.
- **AI:** the DCS option reaches AI aircraft too (tested in DCS, 2026-12). The script counts
  every AI aircraft's shots and wraps `Unit.getAmmo` so MOOSE sees the real loadout run dry
  (guns estimated from trigger time). A fighter goes home when its air-to-air missiles are
  gone, a striker when its bombs, rockets and air-to-ground missiles are gone. AI weapons
  are never deleted either.
- **Briefing:** `story.prologue` opens the mission description (both sides), `story.blue` /
  `story.red` open each side's own task page, then a short "ACE COMBAT MODE" summary (the
  loadouts, the reminder), then the converter's comms list as usual.
- **Switches:** the converter app's "Play style" (campaign's own / Ace Combat / normal),
  convert.bat's play-style question, or `--style campaign|ace_combat|normal`. `ace_combat`
  forces the addon on any campaign (no story, built-in loadouts); `normal` turns it off.

## Spec keys (spec-format.md has the full list)

```yaml
campaign:
  style: ace_combat                 # the addon (yaml: retrocampaign_style)
  ace_combat:                       # optional (yaml: retrocampaign_ace_combat)
    loadouts:                       # omit: 4 built in (Standard, Missile carrier, Strike package, Ace (light))
    - {name: Standard, msl_per_missile: 8, sp_per_store: 4, rkt_per_rocket: 2, min_msl: 24}
    - {name: Missile Carrier, msl_per_missile: 12, sp_per_store: 2, rkt_per_rocket: 1, min_msl: 48}
    - {name: Strike Package, msl_per_missile: 4, sp_per_store: 8, rkt_per_rocket: 4, min_msl: 12}
    - {name: Ace, msl_per_missile: 3, sp_per_store: 2, rkt_per_rocket: 1, min_msl: 8}
    default_loadout: Standard       # name or 1-based number
    rearm: land                     # land | never
    counter_every_seconds: 300      # the counter, when it changed, this often
    low_reminder_seconds: 300
    ai_ammo: true                   # false: AI keeps DCS's unlimited weapons (not recommended)
    gun_rate: 50                    # AI gun rounds per second of trigger time
story:                              # top level (yaml: retrocampaign_story); optional
  title: ACE COMBAT - <NAME>
  prologue: |
    ...
  blue: |
    ...
  red: |
    ...
```

The builder writes them into the yaml and warns on an unknown style. The converter warns
(and ignores) unknown option keys.

## Only the AI part (`ai_only: true`)

```yaml
campaign:
  style: ace_combat
  ace_combat: {ai_only: true}
```

For "the Ace Combat AI without the rest": an AI fighter goes home when its air-to-air missiles are
gone, a striker when its bombs, rockets and air-to-ground missiles are gone
(`runtime/acecombat/rc_acecombat_ai.lua`, the only script added). Weapons stay limited for everybody;
no counter, loadouts, F10 menu, messages or mode text. The shot counting and the `Unit.getAmmo` wrapper
stay out too: with limited weapons DCS's own count is right, and both together would count each shot
twice. `story:` still goes into the briefing. Example: `campaigns/ace_black_tide_2021`. Checks: the
converter log says `Ace Combat (AI part only...)`, the miz check `'unlimitedWeapons': False`.

The other AI change of that time, more AI aircraft near players, is no part of the mode: every
mission has it through `campaign.personality` (`air_offensive` x1.35, the most).

## Writing the story

- **Three texts, not one.** The prologue is the shared history both sides accept (dates,
  the trigger event, what happened in the first days). `blue` and `red` are each side's own
  briefing: same facts, their own version of who is right (the invader's "reclamation" is
  the defender's "invasion"). Neither side's text should read the other's lore.
- Each side's text: who is speaking (a commander, with a callsign or name), the situation
  in their words, **YOUR WAR** (what this side must take or hold, naming the real bases and
  fronts of the campaign so pilots can find them on the F10 map), **THE ENEMY** (their aces,
  their superweapon or key sites, carriers), **FRIENDS** (AWACS callsign, carrier, helicopter
  bases). 1,500-2,500 characters each; plain text (DCS shows the task page as text).
- Ace Combat touches: a named player squadron with a nickname the enemy uses ("the
  Kingfisher"), a named enemy ace squadron flying at a real base in the campaign (give that
  squadron its `name:`/`nickname:` in the spec), an AWACS with a callsign, a superweapon or
  strategic site represented by a real objective (an S-300 site named "ARCLIGHT Battery").
  Only promise what the campaign has: every site, squadron and carrier named in the story
  must exist in the spec.
- **Fiction in a real place:** keep the map's real airfield and town names in the "YOUR WAR"
  lines (players navigate by them); invent nations, people and history. In a Strangereal-style
  world, light references to its canon (the Ulysses asteroid, the satellite-less years) are
  background only; the nations and characters are original. Never reproduce a game's own
  characters, squadrons or plot.
- **Fiction factions:** country `Combined Joint Task Forces Blue` / `Red`, an invented name
  and description, a mixed inventory is fine (Ace Combat nations fly anything), still catalog
  names only and still the best module per type. Era rules (`restrict_weapons_by_date`) may be
  off for fiction; say so in the description.
- **Real campaigns:** the addon is a play style; a story is optional. If you add one, keep it
  factual or label it "what-if".

## Checks

- `validate_campaign.py` runs the converter: the log line `play style: Ace Combat (...)` and
  `'unlimitedWeapons': True` in the miz check show it took. The converter also writes
  `out\<id>\RetroCampaign_AceCombat.lua` (the config table on top: the loadouts).
- Tests: `converter/tests/test_acecombat.py` (yaml, briefing, counter, loadouts, reminders,
  message switches, AI ammo and going home, nothing removed).
- In DCS: `[RC] acecombat: loaded (loadouts: ...)` in dcs.log; the counter 5 minutes after
  the first shot; an AI fighter turning home after its missiles are gone.
