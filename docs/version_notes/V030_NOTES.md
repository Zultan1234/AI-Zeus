# AI Zeus V030: group-sized operations you have to work for

V030 is V029 plus the owner's notes after the V029 test ("The Grey Case", 2026-11-29). That op was over in 15 minutes: 9 enemies planned for one player, no QRF, the target marked on the map at once, and the informant walking the player to the door.

## Start
- **Agent:** `start_v030.bat`.
- **Mission:** `AI_ZEUS_TEST_ALTIS_V030`. It is V029 plus `aizeus30.sqf`, which raises the unit limits for group operations (90 units for actions, 110 in all).
- **Voice:** Voice Agent V004 as before. It now reads the key from the V030 start file first.

## What changed
### 1. Enemies for the group
- **Group size:** "for 4 people" (or "three players") in the request decides it. Otherwise the plan uses the players in the game, at least `players_default` (4).
- **Difficulty:** normal, "hard"/"harder" (about 1.4x) or "easy" (0.7x), from the request or the config.
- **For 4 players, normal:**
  - each lead: a fireteam, plus a patrol at the action lead;
  - the building: 13 men over its floors, a fireteam patrolling outside, and 2 guarding the hostage;
  - the QRF: 10 men;
  - the road home: 6.
- That's about 40–45 over the whole operation, but the QRF only arrives after the fight at the building starts.

### 2. The QRF and the road home
- **QRF:**
  - When a player is within 150 m of the final site, or its task is contested, HQ warns once: "Intercepted radio: they're calling for help in <town> - trucks coming from the <direction>. A few minutes out."
  - Then the QRF leaves in trucks of up to 8, from a hidden road 1.2 km out on the far side of the site, never within 700 m of a player.
  - It drops off 350 m short and assaults.
- **Road home:** once the final task is done and you are 700 m on your way back, HQ reports a checkpoint on your road. It has men beside it; go round it or through it.

### 3. Find it yourselves
- **Leads:** a search circle of 350 m (the site somewhere inside it, not at the centre) with the short tag. Never the exact spot.
- **The final site** is never marked. The clues describe it from real, measured things:
  - the building type and storeys;
  - the side of town;
  - a real landmark within 150 m ("a 2-storey house on the north side of <town>, near the church").
- **"Target"** appears only when a player is at the site.
- **The hunt** (from V029) now works in small towns too: it checks up to 40 buildings, down to 110 m apart.
  - Its houses are described in the clues.
  - The map shows one orange "Search" circle over them, with no "?" on each house.
- **Papers** no longer drop a marker on the exact place.
- **NPCs describe; they don't point.** An NPC can't mark the secret place or give turn-by-turn directions to it, and walks you at most to 300 m short of it.

### 4. The roads
- **About half the diversions are fights:**
  - an enemy checkpoint across the road (HQ reports it);
  - an ambush team beside the road (HQ warns about half the time);
  - a stranded car that is bait.
- **On foot:** a patrol crossing.
- **The calm ones:** a stranded driver, a herd, a burnt-out wreck.
- **More of them:** up to 8 per operation; every journey of 1.1 km or more gets one, and journeys of 2 km or more get two.
- **Mines, conservatively:** at most one IED per operation (`mines_per_op`).
  - Never the first diversion.
  - Always a warning sign beside it, and HQ: "locals report something buried by the road ahead".

### 5. People who confuse you
- **The false guide:**
  - The story can make one (character role `false_guide`). Otherwise one is added with `false_guide_chance` (50%).
  - He stands in the hunt's town, friendly and a bit too eager.
  - If you let him show the way, he leads you to a real place 350–1100 m away, at least 400 m from the target. A fireteam lies in ambush there; it is built only when he starts leading.
  - Near it he runs.
  - **Fair warning:** the real informant says he doesn't trust him, and the guide is nervous.
- **Unreliable locals:** about 30% of ordinary locals (not the story's people) guess, mix up which side of town things are on, and exaggerate numbers. They never invent buildings.

### 6. A new story every time
- **Why every op was the same courier-van story:**
  - `operation.json` still had old secret story notes ("a coastal fishing town with docks... Kostas, a nervous fisherman") and the line "mahdi, solo rifleman";
  - both were fed into every new operation, along with a worked example in the V028 prompt.
- **Now:**
  - An operation asked for in chat or on the dashboard starts with a clean story. The old notes are saved to `operation_owner_backup.json`, the players line says the group size, and the difficulty comes from the request. `/op plan` from the console still uses `operation.json` as you wrote it.
  - The story model gets the last 6 operations, from every agent version's plan files, and must make something different: another kind of job, town and people. A name used before is replaced.
  - The prompts' worked examples are placeholders now, not taken from any operation.
- **Small guards:**
  - Zeus doesn't spawn more arsenal boxes next to the ACE Arsenal at HQ.
  - Nobody can make a second commander at HQ.
- **ACE fix:** Zeus's own arsenal boxes (the `arsenal_box` tool) were vanilla only; in the V029 test the player said "not interactable with ACE". With ACE Arsenal loaded, a full box is now also an ACE Arsenal (`aizeus30.sqf`).

## Config (`v030`)
| Setting | Value | Meaning |
|---|---|---|
| `players_default` / `difficulty` | 4 / normal | Group size and difficulty when the request doesn't say |
| `qrf` / `qrf_delay_s` / `wave_home` | true / 45 / true | QRF after the warning; checkpoint on the road home |
| `search` / `search_circle_m` | true / 350 | Search circles, no target marker |
| `fight_share` / `mines_per_op` | 0.5 / 1 | Share of road fights; IEDs per operation |
| `false_guide_chance` / `unreliable_locals` | 0.5 / 0.3 | Traitor chance; share of unreliable locals |
| `fresh_story` / `recent_ops` | true / 6 | A clean story per request; how many past ops to differ from |

Also changed: `v025.diversions` 8, `v025.diversion_gap_s` 120, `v026.two_per_leg_m` 2000, `v029.shell_gap_m` 180.

## Tests
- `python3 -m unittest discover -s tests -p 'test_v0[23]*.py'` in `Agent_V030`: **182 OK** (158 old + 24 new in `tests/test_v030.py`).
- The new tests include a whole operation on the fake game: leads → the hunt (decoy, decoy, real) → the QRF only once a player is at the real place → "Target" marked only then.
- **Offline smoke test:** the real agent was built offline. The director runs with a V028 plan; the prompts have no operation-specific examples; the budget for 4 is 13 in the building.

## [ARMA] Check these first
1. **Ask for the group:** "make an op for 4 people". The console prints `V030 plan: planned for 4 players (normal): building 13, QRF 10, road home 6`.
2. **The story is new:** not a courier and Kostas again.
3. **The map:**
   - leads are red circles, and the final site has no marker;
   - the hunt is one orange "Search" circle;
   - "Target" appears only when you're there.
4. **NPCs:** asking for the exact place gets a description, not a marker; the informant stops short of the place.
5. **QRF:** HQ's warning when you reach the building, then trucks from the far side a few minutes later.
6. **Road home:** the checkpoint report, then the checkpoint ahead.
7. **Diversions:**
   - fights on the roads;
   - at most one IED, with a sign and an HQ warning.
8. **ACE:** the "Arsenal" box at HQ and any box Zeus makes both open with the ACE interaction.
9. **False guide** (50% of ops): a too-friendly local offers to show the way; the console prints `V030 false guide: ...`.
