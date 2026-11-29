# AI Zeus V028: spread-out operations with choices

V028 is V027_SPUI plus the changes from the 2026-11-27 playtest of Operation Lost Parcel. Lost Parcel was only an example; nothing here is tuned to it.

## Start
- **Agent:** `start_v028.bat`. The dashboard opens at http://127.0.0.1:8765.
- **Mission:** `AI_ZEUS_TEST_ALTIS_V028`. It is V027 plus `aizeus28.sqf`: the briefing page, time of day, stealth, undercover, and who hears an NPC.
- **Voice:** `Voice_Agents\Voice_Agent_V004\start_voice_v004.bat`, choice 1. Start the bot's TeamSpeak with `C:\TS3_AIZeusBot\START_BOT_TEAMSPEAK.bat`.

## How an operation is laid out now
- **Leads, then a final site.**
  - The operation starts with 2 leads in different towns:
    - an **action lead**: e.g. search a vehicle or a place that has guards;
    - a **people lead**: find a local and win him over. He is wary of armed strangers and talks only when treated decently. He stands still.
  - **Either** lead reveals the final site, through a clue in the papers or from the informant.
  - The final site is **a building to clear room by room**: a CQB stronghold, plus the hostage for a rescue.
  - After that, the way home.
- **Spread out.** Every site is in its own town, at least `v028.min_site_gap_m` (800 m) from the others. If the premise put two in one town, one is moved.
- **Measured spots only.**
  - The vehicle goes on a road.
  - The informant goes in a street or courtyard.
  - The final site is a real building with many positions.
  - There are no more compass offsets from a town centre, so nothing lands in the sea.
- **One budget from the number of players.**
  - **Solo:**
    - 2 guards at the action lead;
    - 6 men in the building;
    - 1 hostage guard;
    - one piece of dressing, at the final site only.
  - **Larger groups:** more men, a patrol, and watchers at the people lead.
  - No automatic decoration sets.
- **Built only when unlocked.**
  - The leads are built at the start.
  - The final site is built when a lead is done.
  - Phases advance on progress, never on a timer.
- **Checked in the game.** Every part built during play is looked for in the game. A missing part is rebuilt once. The console line starts `V028: ... was not found`.
- **Map markers.** Both leads are marked ("Lead A: …", "Lead B: …"). When one lead is done, the other becomes optional and its marker goes away, but you can still play it.

## Truth rules (things that went wrong in V027)
- **Moved tasks.** When a task is moved, its completion check moves too. In V027 the op stalled for 13 minutes on a point in the sea.
- **Completing tasks.** Only the game completes a task. Zeus and HQ can't set a task "captured".
- **Ending the op.** HQ can't say the operation is over while tasks are still open.
- **Story items exist once.** A second van, case or notebook is refused, and players are pointed to the real one.
- **Radio checks.** A radio check isn't an operation request: HQ can't start an operation unless a player asked for one.
- **The operation file.** `operation.json` is never written during play. Live briefing changes go to `operation_live.json`.

## The general's briefing
- When the operation is ready, **General Harlan** (`v028.general_name`) gives the briefing:
  - what HQ knows (the premise only, never the final site);
  - today's objective;
  - the two leads;
  - your choices.
- It is spoken in TeamSpeak in his own voice, and written on the map screen under **Operation → Briefing**.

## Your choices: time and approach
Tell Overlord, by voice or chat, e.g. "we go at night, quietly". HQ uses `op_approach`.
- **Time:** now, dawn, morning, noon, dusk or night. The clock jumps, but only while you're still at HQ.
- **Stealth:**
  - enemy groups start relaxed (SAFE) and spot less;
  - at night they spot even less (×0.6 each, on top of V026's aim);
  - no hidden group sets an ambush ahead of you.
  - They wake up the normal way, by seeing or hearing you.
- **Undercover:**
  - **When it applies:** in a civilian vehicle, or on foot in civilian clothes with no weapon showing, the enemy takes you for a civilian.
  - **How it breaks:** until you fire (90 s), or a checkpoint looks too closely. A stopped car next to an enemy has a small chance each moment; it is higher in a military uniform.
  - **Hints:** you get a hint when your cover is on, or blown.
- **Road diversions:** they now stop you (checkpoint, herd, breakdown, refugees). No ambush or IED cards while you're driving.

## Voice
- **Short, complete lines.** HQ and NPCs write a separate short spoken line (`voice`), and the bot plays it whole. If there is none, the first complete sentence is spoken; a long one is cut at a clause, never mid-phrase.
- **NPCs within 10 m only.**
  - An NPC is heard only by players within **10 m** (`v028.npc_voice_m`): the bot whispers to exactly them.
  - If nobody is near, nothing is spoken.
  - HQ and the general are heard by everyone.
- **Repeats.** If you say the same thing again within 30 s, it is answered once.
- **Misheard names** are corrected before HQ or an NPC sees them, e.g. "Costas" becomes "Kostas" and "Venny" becomes "Benny".
- **Local words.** Local interjections are for locals only. A NATO corporal speaks plain English.

## Config (`v028`)
| Setting | Value |
|---|---|
| `layout` | true |
| `min_site_gap_m` | 800 |
| `max_town_km` | 7 |
| `min_players_budget` | 1 |
| `general_name` | General Harlan |
| `undercover` | true |
| `npc_voice_m` | 10 |

Also: `v026.two_per_leg_m` is now 6000, so there is one diversion per journey.

## Tests
- `tests/test_v028.py`: 27 tests, including a full controller run on the fake game (leads first, final after any lead).
- Full container suite: 577 tests; the only failures are the known environment ones (DLL delivery and the mission folder path).

## [ARMA] Check these first
1. The first V028 operation: check that the sites are in different towns and on land, and that the van and the informant appear once.
2. `op_approach night`: the clock jumps and the AI spots less. Check undercover in a civilian car, and the hints.
3. The briefing page under the map's **Operation** tab.
4. NPC whisper:
   - Only players within 10 m hear the NPC.
   - Each player must **unmute the bot once per session** in his own TeamSpeak.
   - The bot's server group needs whisper permission (default Normal/Guest usually has it).
