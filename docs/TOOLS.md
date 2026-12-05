# Tools: everything the AI can do in the game

The language model does not write game code during play. It calls **tools**: each one is Python that checks its arguments against the real game, sends tested SQF to Arma through the bridge, and reads back what happened.

**V030 has 123 tools.** 114 are offered to the main brain; the other 9 belong to helper roles (HQ, task officers) and are marked *(helper)*. The list was generated from the code (`agent/zeus_v020.py` and the `zeus22`–`zeus30` packages); each description is the first sentence of the tool's own description.

How the number grew: a handful in V1, 107–109 at the peak of the multi-agent design (V017–V020), 123 in V030. The brain doesn't see all of them at once: it gets the subset that fits the moment (observing, talking, building or live play).

## Contents
1. [Know the world](#know-the-world)
2. [Create units and vehicles](#create-units-and-vehicles)
3. [Build scenes and places](#build-scenes-and-places)
4. [Ready-made situations](#ready-made-situations)
5. [Change things that exist](#change-things-that-exist)
6. [Direct people](#direct-people)
7. [Speak](#speak)
8. [Operations](#operations)
9. [Memory](#memory)
10. [Tasks and helpers](#tasks-and-helpers)
11. [Skills and the retired tool-maker](#skills-and-the-retired-tool-maker)

## Know the world
The agent's eyes: what is really in the game, measured, before it says or builds anything.

| Tool | What it does |
|---|---|
| `get_player_context` | What a player perceives: nearby enemies (with direction), civilians (npc keys), vehicles, objects, place. |
| `sitrep` | EYES: the TRUE situation of a player right now - where (place, building, vehicle seat), what he looks at, who can see him and whom he can see, health/ammo, what he is doing, vehicles around him… |
| `journal` | EYES: the combat journal - how players fought (who killed whom, weapon, range, headshot, whether the victim saw it coming; players hit and from where; their shooting). |
| `look` | See a place or thing with the AI's own camera (a small picture shown ~1 s in the host's corner, then checked by the vision model; the host's view does not move). |
| `player_state` | A player (or 'all'): heal / revive / respawn / stamina_off / stamina_on / zeus / unzeus (zeus/unzeus/respawn only on operator/admin order). |
| `lookup` | Look a person / squad / vehicle up in the WORLD REGISTRY by name or key: who they are, state (alive/dead), where (grid), what they know. |
| `operation_status` | The real state of the current operation (being planned / built / ready / running, objectives). |
| `op_plan` | The operation plan: story, objectives, planned events and their state, what HQ knows. |
| `attachments` | What is attached to what right now (read from the game). |
| `find_vehicles` | Existing vehicles near a location (e.g. |
| `find_class` | Look up Arma class names by a name players use ('AH-6M', 'little bird', 'offroad', 'ammo box', 'CSAT rifleman'). |
| `find_building` | Real buildings near a place, by type. |
| `describe_building` | The measured truth about a building (storeys, size, kind) - use before describing one to players. |
| `find_spots` | Engine-scored terrain near the players (ambush, overwatch, lz, hide...). |
| `find_spot` | Find a FITTING spot for a vehicle/object, sized to it: front (in front of a player), road (side of the nearest road), helipad (a free helipad), airstrip (the nearest airfield), parking (by a… |
| `find_site` | Find good ground near a location (scored by the engine): lz = open flat helicopter landing zone (no buildings/trees/enemies) / staging = road spot out of the players' sight for vehicles to start… |
| `place_for` | The RIGHT spot for a thing, judged by code: aa (ridge with a view, far from HQ) / sniper / overwatch / checkpoint/roadblock (a straight road segment) / ambush (road with cover) / lz (a real… |
| `sites` | MEASURED places near somewhere for a purpose (checkpoint, roadblock, ambush, camp, hideout, outpost, hq, fob, mortar, aa, sniper, lz, staging, market, medical, supplies, hostage, intel, building). |
| `survey` | MAP KNOWLEDGE of an area: helipads, airfields, checkpoint-ready road segments, hilltops, open landing ground, buildings by kind, tables (for intel). |
| `area_map` | The ground around a place at COMPOUND scale (60-150 m): wall and sandbag lines (length, direction), sheds with roofs, gates, helipads, buildings (floors), vehicles - with ids A1, A2... |
| `map_features` | Where this map REALLY has docks/harbours, industry, fuel, military, airfield, church, hospital, castle, market, lighthouse, power, quarry, stadium. |
| `directions` | Real directions from one place to another for a player or an NPC guide: distance, compass direction, places passed on the way and what is there; optionally draws the route on the map (mark=true). |
| `compositions` | Hand-made scenes (ZEC / ALiVE library, Eden / workshop imports) that fit a request: checkpoint, roadblock, camp, outpost, hq, fort, mortar, aa, medical, supply cache, fuel, comms, helipad, crash… |
| `scene_detail` | What is INSIDE a scene you built (build_scene key C..): each structure by meaning (water tower, sandbag bunker 2 floors, barracks, cargo tower...), which side of the scene it is on, how many… |

## Create units and vehicles

| Tool | What it does |
|---|---|
| `spawn_units` | Spawn soldiers of ANY classes/names as one group (e.g. |
| `spawn_vehicle` | Spawn ANY vehicle or object by name or class, EMPTY (crew none - players drive/fly it) or with AI crew. |
| `place_units` | Place a group EXACTLY at a location. |
| `place_vehicle` | Park a vehicle precisely, tested with its REAL size against walls, roofs and other vehicles: mode 'inside' (inside the walled compound around 'near'), 'under' (under a shed / shelter roof; target… |
| `garrison_building` | Put a group INSIDE one building (its real rooms/windows): barracks, HQ, a sniper nest, a commander with guards. |
| `give_kit` | Put a ready kit on a player: the full loadout of a unit class (e.g. |
| `arsenal_box` | Supply box: full (Virtual Arsenal) / ammo / launchers / medical. |
| `change_arsenal` | Change the loadout of AI-created people (not players). |
| `set_pylons` | Aircraft weapon pylons: at / aa / cas (AT+rockets) / rockets / bombs / guns / empty / copy (from copy_from vehicle) or explicit magazines. |
| `set_faction` | A side (east / west / independent) uses a loaded faction from now on: 'rhs russian', 'rhs us army', 'insurgents', 'vanilla', or an exact faction class. |

## Build scenes and places

| Tool | What it does |
|---|---|
| `build_scene` | BUILD A SCENE that looks hand-made: a composition (id from compositions, or words like 'checkpoint', 'insurgent camp', 'mortar pit') fitted to a site (site:X.. |
| `build_set` | Build a SET - a composition WITH PEOPLE, placed where it belongs: checkpoint (proper military checkpoint across a road: bar gate, concrete chicane, ); roadblock (hasty roadblock: concrete blocks… |
| `place_composition` | Place ONE preset composition yourself: aa_site, barricade, burning_tyres, burning_wreck, camp, campfire, checkpoint, command_post, comms_tower, field_hospital, fob, fuel_depot, guard_post,… |
| `scatter_props` | DECORATION: scatter single objects and small piles around a spot so it does not look like one heap and nothing else (crates, barrels, tyres, sandbags, garbage, firewood...). |
| `ambience` | Ask the AMBIENCE OFFICER to dress an area (it picks where; small and believable): e.g. |
| `build_course` | A race course on flat open ground (airfield, runway, field): an oval of cones with tyre walls, a slalom, start / finish flags. |
| `place_intel` | An intel item (documents/laptop/phone/map/photos/briefcase) on a small table, inside a building if given one. |
| `town_life` | How a TOWN lives (people only where the story says they are): level none (empty streets - evacuated / enemy held) / low / normal / busy; mood calm / tense / fearful (fearful = few people, shutters… |
| `civilian_life` | Civilians walk around a town (2-10, talkable) and 0-3 cars drive; they flee from gunfire. |
| `sound` | Sound or music: radio_chatter / generator (bases), alarm (alert), prayer_call / church_bells (only where it fits), music_calm / music_tension / music_action / music_stop (everyone), stop (sound_id). |
| `set_environment` | Time of day and weather (everyone): hour/minute, overcast/rain/fog 0-1, transition_s (0 = now). |

## Ready-made situations
Each one is a whole tested situation that code builds the same way every time. V010 added 14 of these as prebuilt skills; later versions added more.

| Tool | What it does |
|---|---|
| `road_ambush` | A roadblock on a real road + an infantry team hidden on its flank. |
| `ied` | A roadside IED with junk next to it (defusable: explosives specialist / engineer with a toolkit). |
| `minefield` | A mine area (ap or at), marked with signs and a map area unless marked=false. |
| `mortar_team` | Enemy mortar + crew out of sight; when they know where players are, they fire ONE spotting round (HQ warns), then a short barrage near them. |
| `sniper_team` | Sniper + spotter on the highest spot of a tall building near the location; they move after firing. |
| `hvt` | High-value target: an officer (named) with bodyguards, moving between buildings every few minutes. |
| `hostage_situation` | Hostage held inside a building (room farthest from the players) + guards. |
| `downed_aircraft` | Crash site: wreck, fire, 1-3 injured friendly survivors (hold SPACE to help them up; they then follow and board vehicles), an enemy search party converging, and a task. |
| `convoy` | 2-4 crewed vehicles drive a real road route (escort front and back); they react when hit. |
| `vehicle_patrol` | An armed vehicle loops between real towns near the location on the roads. |
| `qrf` | Quick reaction force: a truck with infantry leaves from out of sight near 'from', drives to near 'to', dismounts and pushes in. |
| `defend_position` | Players must hold a place for N minutes; waves come from at most 2 directions and each wave is announced 30 s before (event wave_warning -> HQ). |
| `encounter` | A small encounter on a road ahead of the players, out of their sight: civilian_checkpoint / broken_vehicle / refugees / small_patrol. |
| `zeus_action` | V2 actions that find their own ground: ambush / overwatch / flank / reinforce / artillery (needs location) / smoke / flare / cleanup. |

## Change things that exist

| Tool | What it does |
|---|---|
| `attach_object` | Player attaches ANY nearby object or vehicle to a nearby vehicle (on top, on the back, under a helicopter), also upside_down or sideways. |
| `nudge_object` | Move an ATTACHED object a little relative to its carrier (cm): up (+) / down (-), forward (+) / back (-), right (+) / left (-), and rotate (deg). |
| `detach_object` | Take what is attached to a vehicle off again and set it down next to it (player's request). |
| `replace_vehicle` | Swap a vehicle for another kind (words or class) in the OLD ONE'S EXACT PLACE AND HEADING; the old one is removed, AI crew moves over. |
| `move_vehicle` | Put an EXISTING vehicle (or object) at a fitting spot near a player/place in one step (instant, no crew needed). |
| `set_properties` | General property editor for any vehicle / unit / group: target = key (V12, P3, N5), 'player:<name>', 'vehicle_of:<name>' or 'nearest_vehicle:<name>'. |
| `delete_object` | Remove a vehicle / unit / group (with its AI crew). |
| `teleport` | Move a player, unit, group or vehicle to a location (players: only on operator/admin order or a fair game-master reason). |
| `describe` | Set or correct the registry description / purpose of something already placed (key). |
| `cleanup_unseen` | Delete AI that Zeus placed and no player can see (end of an operation). |

## Direct people
Enemies, civilians and friendly soldiers.

| Tool | What it does |
|---|---|
| `group_play` | COMMANDER: hand an enemy group a PLAY the mission runs directly (fair: it only uses what the group knows): bound / flank / ambush (hold fire until close) / hunt (last known position) / fall_back /… |
| `group_behaviour` | Give an existing AI group (key like P3) a tactical behaviour (LAMBS when loaded, else vanilla): rush / hunt / creep / garrison / cqb (clear buildings) / camp / patrol / assault (to a place) /… |
| `tactical_action` | Squad behaviour on an existing V2 AI group index: bound / suppress / smoke / watch / dynamic_ambush / coord. |
| `move_group` *(helper)* | Order an existing group (key like P3): move to a location, hold, or follow a player. |
| `move_to_spot` | Put men on a MEASURED spot of a scene object: a group (P..) or a person onto 'top' (roof / tower platform), 'floor N' (0 = ground floor) or 'highest'. |
| `passive` | Make an ENEMY group passive (hold fire, weapons lowered, won't engage), parley (passive + the leader faces the players and talks - direct chat reaches him), or hostile again. |
| `surrender` | A broken enemy group (key P..) gives up: hands up, captive, weapons on the ground. |
| `puppet` | DIRECT CONTROL of a civilian / hostage / prisoner / captive (Arma's AI no longer moves him): follow (a player, boards and leaves vehicles with him) / lead (walks ahead to 'to', waits for the… |
| `civilian_order` | A civilian / freed hostage / npc: get_in (a vehicle key, or the player's / nearest vehicle) / get_out / follow (a player, boards his vehicle too) / join (player's group) / stay. |
| `civ_react` | A civilian reacts physically: flee / cower / surrender / calm / approach / follow (the player). |
| `pose` | Make people LOOK alive: a unit or group plays poses from a tested library: guard, watch, idle, sit_ground, sit_chair, sit_table, sit_high, lean, lean_table, briefing, briefing_point, listen,… |
| `ambient_anim` | Old name of pose: a unit/group plays a pose (guard, watch, idle, sit_ground, sit_chair, sit_table, sit_high, lean, lean_table, briefing, briefing_point, listen...). |
| `animate` | Make a player or npc perform: pushups / squats / surrender (e.g. |
| `nearby_help` | The nearest FRIENDLY soldier already near the player walks over and helps: heal (patches him up) / repair (fixes the damaged vehicle next to him) / cover (his team comes and guards him). |
| `interrogate` | Adds 'Interrogate' (hold SPACE) to a captive unit (key N..); he then tells the TRUTH about the nearest enemy group and it is marked on the map. |
| `hold_action` | Add a hold-space interaction to any object/person (search a body, talk, disarm a bomb, use a radio...). |
| `brief_npc` | Make someone a CHARACTER: name (their in-game name is changed to it), role, persona, what they know, secrets, relations. |
| `soldier_order` *(helper)* | The soldier the player is talking to does something on the spot: follow (the player) / hold / regroup. |

## Speak
Who says what is a design rule: Zeus in global chat, HQ on the side radio (only what HQ could know), NPCs only to players within earshot.

| Tool | What it does |
|---|---|
| `gm_say` | Zeus/game-master text. |
| `radio` | HQ speaks on the side radio net (real side channel). |
| `npc_say` | A civilian (npc key, or nearest to the player) says something; only players within 30 m read it. |
| `release_intel` | HQ learns a fact from a source (budgeted, a few an hour): after this HQ may say it on the radio, naming the source. |
| `tell_comms` | Brief HQ (the radio officer) with something it should know or pass on when players ask. |
| `smite` | Zeus punishment: warning (lightning bolt next to them) / wound / lightning (strike on them) / kill. |

## Operations

| Tool | What it does |
|---|---|
| `request_operation` | Start an OPERATION / mission for the players (any size). |
| `design_operation` | Create a whole layered operation fast: one design call writes 2-4 phases (objectives, defenders, patrols, civilians with an informant, briefing, counter-attacks/QRF later) and code deploys them as… |
| `start_operation` | Start a timed operation (clock shown every cycle; you get a 3-minute warning and a TIME UP order). |
| `set_objective` | Create/update an objective (map area + task). |
| `update_briefing` | The operation really changed (a twist, a new objective, the players took another route): write the new short briefing into operation.json (the owner sees it) and say why. |
| `event_done` | Report a planned event: done (what you built) or not now (done=false, why; it is tried again later). |
| `fire_event` | Bring a planned event forward now (e.g. |
| `op_approach` | How the players go in, when they choose it in the general's briefing: time (now, dawn, dusk, night; the clock jumps) and style (loud, stealth, undercover). |
| `reveal_person` | The players have learned about a secret person (a hostage kept secret for a twist): now give them the task and the map marker. |
| `reveal_intel` | Put an intel marker on the map (e.g. |
| `mark` | Put ONE purposeful marker on the players' map (objective, meet, rally, danger, route, extract, target, info) - the same purpose+subject moves its old marker instead of adding clutter. |
| `draw_map` | Draw a short, clean briefing map for the players from a DESCRIPTION (objective, LZ, rally, extraction...). |
| `clear_map` | Remove the markers YOU drew (scope 'mine' = this task/operation, 'all' = every AI Zeus marker). |
| `set_permissions` | What players may get from HQ's quick path (vehicles, crates, medics...) during this operation. |
| `complete_order` | Mark an ACTIVE ORDER fulfilled (only when it really is). |
| `end_operation` | Close the active operation (after debriefing the players). |

## Memory

| Tool | What it does |
|---|---|
| `remember` | Write a note for later cycles. |
| `remember_player` | Keep a short fact about a player for later sessions (what they like, a promise, a running joke). |

## Tasks and helpers
Older multi-agent parts kept for compatibility: task officers do jobs that take time, and code checks the result.

| Tool | What it does |
|---|---|
| `assign_task` | Give a job that takes time in the game to a TASK OFFICER (it plans where/how, acts, and code verifies it): transport (extraction/insertion) / support (engineers, medic, ammo) / reinforce / move… |
| `cancel_task` | Cancel a task on the board (state why). |
| `transport` *(helper)* | Move players with a vehicle: it drives/flies to pickup, waits for the passengers to board, goes to dropoff, waits for them to leave, returns. |
| `send_support` *(helper)* | A support team DRIVES in from a staging road out of sight: engineers (repair truck; to=a vehicle key like 'V7' repairs it) / medic (treats players) / ammo (drops a crate) / infantry (fireteam… |
| `set_criteria` *(helper)* | TASK OFFICER: how code verifies your task is done. |
| `task_note` *(helper)* | TASK OFFICER: one line for HQ with details players need (LZ location, which road, what vehicle). |
| `ask_director` *(helper)* | HQ asks COMMAND (the Director) - for any request (extraction, support, reinforcements, new task) or info you don't have. |
| `forward_to_zeus` *(helper)* | Pass a player's request (extraction, support, new task...) to the Director, who will actually do it. |
| `answer_comms` *(helper)* | COMMAND's answer to HQ's question (after assigning a task if you approve a request). |

## Skills and the retired tool-maker

| Tool | What it does |
|---|---|
| `use_skill` | Run a LIBRARY SKILL (listed in the system prompt). |
| `create_skill` | ONLY if no tool or skill can do it: define ONE new atomic, general skill (one capability, specifics are parameters). |
| `hold` | Do nothing now (state why). |

## Skills in files

Besides the situation tools above, two skills are stored as JSON in `agent/skills/` (`send_force_to_position`, `withdraw_groups`) and run with `use_skill`.

## Shortcuts (no model call)

Simple requests such as "give me a quad" or "heal me" are matched by code (`agent/zeus10/shortcut.py`, `agent/zeus13/quick.py`) and done in about a second, without asking the language model.

## The tool-maker that failed

`create_skill` let a coder model write new skills in a safe mini-language, checked by a linter and a simulator. It is still in the code but retired: the light model's code passed our checks and then broke inside Arma, and testing new code during a live mission can stop the mission's scripts. See README section 4.4.
