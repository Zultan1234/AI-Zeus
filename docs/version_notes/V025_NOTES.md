# AI Zeus V025: fixes from the V024 playtest

V025 builds on V024 (`zeus_v025.py` → `zeus_v024` → `zeus_v023` → `zeus_v022` → V020). It runs with the mission `AI_ZEUS_TEST_ALTIS_V025.Altis`. V024 and its mission are unchanged.

## What the V024 logs showed (session of 2026-11-19, mahdi and amsid)

| Seen in the log | Cause | V025 |
|---|---|---|
| The op waited in AWAITING_ADMIN for 9 min; "go" was typed 6 times, plus "@zeus I AM AN ADMIN GO" | `chat ignored (callout): mahdi: go`. The radio-callout filter treated a bare "go" as Arma's own radio. No admin was configured and the host check failed. | Typed go / GO / goooo / "@zeus go" now count as chat. With no admins listed, any player's go starts the waiting op (`v025.anyone_can_approve`). |
| "Zeus can you start building the op?" drafted a third plan | A new op request was accepted while an op was waiting | While an op waits, "start/build/launch the op" approves it. While an op is live, no new one is drafted; Zeus replies with the status. |
| "the story needs warehouse and there is none near the area" failed the op twice | A mandatory landmark was missing | Never a failure now: an ordinary building is dressed as the missing landmark. |
| The briefing said "between HQ and factory" | The area moved to a map label ("factory" is a NameLocal, not a town) | Only real towns can be chosen. A town a player named in chat in the last 10 min is kept (amsid asked for Gravia). |
| No diversions on the way. E1 (broken car) fell due inside the warehouse fight; E2 (donkey cart) fell due back at HQ. | Diversions were clock/objective events. The planner also labelled them "pressure"/"atmosphere", so "fewer than 2 diversions" was logged 5 times. | **The code owns diversions** (`zeus25/travel25.py`); see below. |
| No CQB | Strongholds were 4 men in any building | Every op has one building to clear room by room; see below. |
| Map still cluttered: "3 done, 6 markers", plus intel, hold and drawing markers | Every finished leg kept its arrows; old markers were never removed | Only the last finished leg is drawn. A map janitor hides old intel, hold and enemy markers after 5 min and drawings after 10 min, and keeps at most 8 AI markers visible. Nothing near the current objective or made by a player is touched. |
| Script error 00:24:17 `isOnRoad (_s + [0])`, "4 elements provided" | My V024 wrapper made `clearSpot` return [x,y,z], which broke every 2-D caller | The wrapper is removed. The one V015 caller that needed 3-D pads it itself. |
| `unknown location 'objective:O3'` and `'vehicle:M1083A1P2'` | The location parser didn't accept those forms | `objective:O3`, `vehicle:/npc:/unit:...<key or name>` are accepted. |
| "the tank WAS fine why did u move it" | After `replace_vehicle` the tool said "place_vehicle can move it", so the brain moved it | Now it says to leave it in place. A move in the same turn is refused unless a player asked for one. |
| "one of the HEMTTs was the ammo variant, but you made both transport" | The replacement class was chosen from words only | The old vehicle's job (ammo/fuel/repair/medical) is read from the game and added to the words. |
| "Engine won't let me write your kit" (it can) | There was no tool | `give_kit(player, kit, to=player\|box)` puts a unit class's full loadout on the player, or puts a box with exactly that kit at his feet. |
| HQ refused "case is ours" | HQ never learned what the players did | HQ learns objectives taken, intel taken, and hostages freed or brought home. |
| Notes typed in the console were lost | V020 has no `/note` command | `/note <text>` saves to `logs/notes_<date>.md`; `/notes` lists them. In-game chat starting `note:`, `feedback:` or `bug:`, or containing "for feedback", is saved there too. |
| `Error compiling 'HitEngine' in 'hithull'` at 00:01:57 | The RHS AH-6M config, not AI Zeus | Nothing to fix on our side |

## Diversions on the way (travel25.py)
- Each operation owes `v025.diversions` diversions (default 2, at most 3). The plan's diversion events are used first, in order.
- A diversion is only placed while the players are travelling:
  - someone has covered 120 m or more in the last minute (by car or on foot);
  - nobody is within 500 m of HQ, and nobody is within 650 m of the current objective;
  - there is no contact and nobody is badly wounded;
  - at least 150 s have passed since the last diversion.
- It is placed on the road ahead of the players, out of sight, using V013's tested cards: stranded civilian, checkpoint, ambush, IED, livestock, wreck, patrol crossing.
- There is also a new **bomber**: a civilian in a black vest who runs at the nearest player once he is about 140 m away. Bombers only appear when the story has insurgents or bombers (`v025.bombers`: story | always | never).
- The plan text decides the card ("donkey cart" → livestock, "broken car" → stranded civilian).
- The brain is told what is really there so it can name and brief the person. It never announces the diversion.
- About 40% of diversions get a small black "?" on the map. It disappears when the players get there.
- Planner output is normalised: diversion-like events are relabelled, and if fewer than 2 remain, simple ones are added. The event runner never fires a diversion by the clock.

## Close quarters
- The designer is asked for a building to clear room by room in every op. If the plan has none:
  - the biggest stronghold becomes one (6+ men, `cqb`);
  - or, if there is no stronghold, one is added at the last clear objective.
- This also applies to plans loaded from the plan file.
- `garrison_building` with 5+ men (or `cqb=true`) takes the building with the most rooms nearby (`AIZ25_fnc_bigBuilding`). The men are spread over every floor: most hold a room or a window, and two walk between rooms until a player is within 45 m, then hold a doorway (`AIZ25_fnc_cqbFill`).

## Config (`v025`)
`diversions` 2, `diversion_gap_s` 150, `question_marks` 0.4, `bombers` "story", `anyone_can_approve` true, `max_markers` 8.

## Still to do (V026)
- The NPC actions system (a companion picks up a weapon if he is able to fight; a mechanic fixes a car for a price or under threat). It was deferred again so the operations could come first.

## Tests
- `tests/test_v025.py`: 26 [SIM] tests.
- Container: the whole suite passes, apart from the known environment failures (no DLLs in the container, and the sqflint crash).
- [ARMA] Not yet verified in game. Things to check in the next playtest:
  - a diversion appears on the drive out and on the drive between objectives;
  - the CQB building has men upstairs;
  - "go" starts the op;
  - the map stays clean;
  - `/note` writes the file.
