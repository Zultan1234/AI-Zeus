# AI Zeus V029: the commander's briefing, the hunt, radio and ACE

V029 is V028 plus everything from the 2026-11-29 playtest ("The Beer I Owe") and the owner's wishes after it. Nothing is tuned to that one operation.

## Start
- **Agent:** `start_v029.bat`. The dashboard is at http://127.0.0.1:8765.
- **Mission:** `AI_ZEUS_TEST_ALTIS_V029`. It is V028 plus `aizeus29.sqf` and `aizeus29_ace.sqf`, and every heal goes through the ACE-aware heal.
- **Voice:** `Voice_Agents\Voice_Agent_V004\start_voice_v004.bat`, choice 1, as before. It now reads the DeepSeek key from the V029 start file first.
- **Launch order:**
  1. your TeamSpeak;
  2. the bot's TeamSpeak (`C:\TS3_AIZeusBot\START_BOT_TEAMSPEAK.bat`);
  3. the agent;
  4. the voice agent;
  5. Arma.
- `_to_delete\start_v028.bat` is a stray copy from making the folder. Delete it.

## How an operation runs now
1. **Ask once.** The dashboard's "create a mission", chat or console makes ONE plan and shows the idea.
   - `go`, `/go`, `go start the op` and `/op start` all start that plan.
   - While a plan waits for go, or an operation is running, nobody (the director, HQ or Zeus) can ask for another one.
2. **The commander in the barracks.** When the operation is READY, the general stands in a building with rooms at HQ (military buildings first).
   - Zeus says in text where he is, and a blue **Briefing** flag marks the spot on the map.
   - Nothing is spoken yet.
   - He waits until every living player is within 15 m of him (`room_m`), or until someone in the room says "we're here".
3. **The briefing.**
   - He briefs in person, whispered in TeamSpeak only to the players in the room.
   - The same text goes on the map's **Operation → Briefing** page.
   - Then he takes questions. Every line a player in the room says (voice, or direct/side chat) goes to him.
   - He answers only from what HQ knows: never the final place, never enemy numbers.
   - He takes your choices ("we go at dusk, quietly") and sets them.
4. **"Move out"** ends the briefing.
   - Only then does the operation go live: the task markers, the op clock, the journey and HQ.
   - An admin's `go` while READY still launches at once (an override).
5. **Leads, then the hunt.** The two leads are as in V028, but neither one names the final place any more. A lead says the target is moved between houses in a town.
   - **Three possible places:** three real, enterable buildings in that town are marked **? 1 / 2 / 3**.
   - **Decoys:** a place you come within 350 m of, while two or more are still undecided, is a decoy. It has papers saying he was moved on, which is true, and the first decoy also has two guards.
   - **The real place:** when only one place is left undecided, he is there. A car with 2 men pulls away from the decoy you are closing on and drives to it (once). Chase it, or follow the clues.
   - **Building it:** the real site (stronghold, hostage, case) is built there only while every player is 300 m or more away (or after 3 minutes). The "?" markers go, and **Target** is marked.
   - **Two teams:** with two teams, the place checked last is the real one, so both teams' work matters.
6. **The building and home:** as in V028, but the hostage is now inside the building you clear.

## What was fixed (V028 playtest)
| Problem | V029 |
|---|---|
| The director brain crashed on every turn (`KeyError: 'deployed'`), so there were no events, no reactions, late HQ and no screenshots | Plans are normalised; a controller-run plan is summarised from the controller; the runner never deploys it. Test: `test_the_brain_context_with_a_v028_plan`, and a real build was checked offline (`obs()` with a V028 plan) |
| The informant was named "Mahdi" (the player) | A character named like a player (live players, `memory/players`, admins, TeamSpeak names) gets a local name everywhere in the premise; the registry refuses one too |
| Automatic decoration at every lead (observation post, supply dump, 2 extra enemies) | Off for operation sites (`v029.no_op_decoration`, `features.auto_decorate: false`) |
| "Listen up." lost the facts; HQ's line was cut twice | A tiny opener keeps the next sentence; a `voice` line written by the model is said whole (up to 26 words); briefing lines are never cut. The bot itself does not cut agent lines (it only cuts its own local NPC replies) |
| "Nobody within 10 m" while the player was talking to the NPC | If the game can't find the NPC object: his last known position, plus the player who just spoke to him |
| Invented places ("fish warehouse", "shed on the waterfront") | The premise rule forbids building uses. The text is scrubbed unless the place is measured or a real map feature of the town. Task names are written by code ("Search the van near Telos", "Find Kostas in Anthrakia", "Rescue Benny Marsh") |
| Lead markers stacked on each other | The game's own task markers (the full sentence) are hidden, and so are the controller's extra objective markers. There is one short tag per task ("A: van", "B: contact", "Target", "HQ"); two closer than 300 m become one; a label on a town name is moved off it |
| Benny was not in a building | The stronghold is built first, and the hostage goes into that same building (its rooms) |
| Few diversions | A spot ahead out of sight is searched at 5 distances. Diversions per op went from 2 to 6; journeys of 3 km or more get two |
| NPC honesty ("I've got it": a weapon he can't pick up) | `npc_say` refuses claims of taking, grabbing, driving, shooting, carrying or handing over. NPCs are told what they can do: talk, follow, lead, wait, board |
| Local words in a soldier's lines | Stripped for anyone with a rank or role that isn't local (soldier, courier, pilot, the commander) |
| The op ran through two premises | One path (above) |

## TFAR
- When TFAR is loaded, the mission sends every radio key press and release (who, SR or LR, frequency).
- **On the HQ net:** while a player transmits on the HQ net, his voice goes to HQ. He doesn't have to say "Overlord".
- **Off the radio:** his voice goes to the NPC next to him, or to nobody. "Overlord" said off the radio reaches no one.
- **The HQ net:** any LR radio (`v029.tfar.hq_lr_any`), plus the frequencies in `v029.tfar.hq_freqs` (e.g. `["100"]` for an SR channel).
- Typed side chat still reaches HQ.
- **Without TFAR** nothing changes.
- TFAR still mutes the bot locally: every player unmutes it once per session.

## ACE (only when `ace_main` is loaded)
- **Medical:**
  - every AI Zeus heal (Zeus or admin `set_properties heal`, nearby help, an `*action*` heal) is a full ACE heal: wounds, blood, pain and unconsciousness;
  - a player going unconscious is "down", never dead; the director is told so.
- **Captives:**
  - the hostage is zip-tied, and players release him with the ACE interaction (hold space still works);
  - a group that surrenders puts its hands up the ACE way;
  - any enemy a player zip-ties counts as a prisoner (a `captured` event).
- **Interaction:** every AI Zeus hold action (free, take intel...) is also an ACE action.
- **IEDs:** AI Zeus IEDs are real mines, so ACE defuses them; a defused IED is reported.
- **ACE Arsenal** (when `ace_arsenal` is loaded):
  - one arsenal box is placed at HQ when the mission starts, on a free spot, marked **Arsenal** on the map;
  - it holds everything the loaded mods have (`v029.ace_arsenal.full`);
  - players open it with the ACE interaction on the box;
  - HQ and Zeus point players to it;
  - turn it off with `v029.ace_arsenal.enabled: false`.
- **Without ACE:** the layer stays off, with no errors and no change. ACE with no medical works too: only the parts that are loaded switch on.

## Config (`v029`)
| Setting | Value | Meaning |
|---|---|---|
| `no_op_decoration` | true | No automatic decoration around operation sites |
| `whole_words` | 26 | A model-written spoken line is said whole up to this length |
| `shell_game` | true | The hunt |
| `shell_places` | 3 | Possible places |
| `shell_gap_m` / `shell_radius_m` | 300 / 700 | How far apart, and within how far of the town centre |
| `shell_approach_m` / `shell_check_m` | 350 / 30 | Decided when this close; checked when this close |
| `shell_build_far_m` / `shell_build_wait_s` | 300 / 180 | The real site is built when everyone is this far away (or after this long) |
| `commander.enabled` / `room_m` | true / 15 | The commander in the barracks; how close counts as "in the room" |
| `tfar.mode` | auto | auto (on once TFAR is seen) / on / off |
| `tfar.hq_lr_any` / `hq_freqs` | true / [] | What counts as the HQ net |
| `ace_arsenal.enabled` / `full` | true / true | With ACE Arsenal: one arsenal box at HQ, with everything the loaded mods have |

Also changed: `features.auto_decorate` false, `v025.diversions` 6, `v026.two_per_leg_m` 3000.

## Tests
- Device: `python3 -m unittest discover -s tests -p 'test_v02*.py'` in `Agent_V029`: **158 OK** (126 old + 32 new in `tests/test_v029.py`).
- The new tests include a full controller run of the hunt on the fake game (lead done → decoy, decoy → real site built at the last place) and the commander from placing to "move out".
- **Offline smoke test:** the real agent was built offline (`z.build`) with every V029 hook in place; the director's prompt and `obs()` ran with a V028 plan loaded.

## [ARMA] Check these first
1. **The briefing:**
   - the flag on the map, and the commander standing inside a building at HQ;
   - nothing is spoken until everyone is in the room;
   - the TeamSpeak whisper reaches the room;
   - questions get answers;
   - "move out" starts the op (the markers appear only then).
2. **The hunt:**
   - the three "?" markers;
   - the papers and guards at the first decoy;
   - the getaway car;
   - the real site appears out of sight; Benny is **inside** the building.
3. **Markers:** short tags only, and no full task sentences on the map.
4. **TFAR:**
   - talking on LR reaches HQ without "Overlord";
   - "Overlord" said face to face reaches nobody;
   - the console prints `V029 mods: ... TFAR on`.
5. **ACE (its own session):**
   - the console prints `V029 mods: ACE on {...}`;
   - a heal wakes an unconscious player;
   - release the hostage with ACE;
   - zip-tie a surrendered enemy;
   - defuse an IED;
   - the Arsenal box at HQ opens with the ACE interaction.
   - Not tested in Arma yet: the ACE event names `ace_unconscious`, `ace_captiveStatusChanged`, `ace_explosives_defuse` and `ace_medical_treatment_fullHealLocal` (ACE 3.x). If one doesn't fire, the rest still works.

## Left for later
- **Voice agent:** the voice agent itself is unchanged (V004). Its config only lists the V029 key file first.
- **Commander placement:** HQ needs a building with at least 2 rooms within 150 m. If there is none, he stands at the HQ point.
