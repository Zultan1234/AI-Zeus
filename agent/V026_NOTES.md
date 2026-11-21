# AI Zeus V026: fixes from the V025 playtest

V026 builds on V025 (`zeus_v026.py` → `zeus_v025` → … → V020). It runs with the mission `AI_ZEUS_TEST_ALTIS_V026.Altis`. V025 and its mission are unchanged.

## What the owner and the V025 logs showed (2026-11-20, mahdi and Phantom, "The Grey Case")

| Problem | Cause in the log | V026 fix |
|---|---|---|
| "Meet Kostas" was marked done though nobody found him | mahdi was teleported onto the meeting spot, and the task was a plain "reach". The V023 meet check looked for the full name "Kostas Vlachos" in "Meet Kostas at the docks", so it never matched. Kostas was also wandering 120 m away from the marker. | A meet task now needs a **real talk**: a player speaks to him in direct chat, or uses **"Talk to Kostas"** on him. When the task becomes current, he gets that action and stops wandering, and the task marker moves onto him. Any part of his name is enough to match. |
| "Recover the grey case from the fish warehouse: done" fired when the notebook in the van was taken, 2 km away | Tasks still waiting for an earlier one were checked anyway, and "intel" meant any intel anywhere | Only the current tasks are checked. An intel or search task needs something taken near that task's own place. |
| "Bring the grey case back to HQ: done" and "Case is home" came when Phantom respawned at HQ | An arrival counted no matter how the player got there | Only travelled arrivals count: a jump of 300 m or more (respawn, teleport) doesn't count for 2 minutes. A task at HQ also needs every other main task done first. |
| The brain was told "objective captured" and believed it | The game's own task zones flip to "captured" whenever someone walks in | That event is now reworded for the brain: "a player walked into the zone, the task is NOT done (needs …)". |
| No diversions on the road | The drive to the van took 90 s. V025's conditions (moving, far from HQ and the objective, a 60% roll every 10 s) left a 30 s window. | **Every journey of 1.1 km or more gets one.** It fires when the nearest player has covered about half the journey. That point is a line across every road, so taking a different road can't skip it. It is placed on the road ahead of that player, out of sight, and close enough to reach before the task. Journeys of 2.8 km or more get two (at 35% and 70%). Contact delays it; within 700 m of the task it is dropped. |
| The AI is too accurate | Default skill | Every AI unit: aiming accuracy 0.18, shake 0.22, spotting 0.65 (`v026.ai_accuracy`, `ai_shake`, `ai_spot`). Re-applied every 20 s to new units. |
| The gun on the truck floated and was not in the bed | "Bed" was a guess from the bounding box, and the box's origin isn't its bottom | `AIZ26_fnc_bedY` finds the real bed with rays along the truck (the low, flat run at the back) and centres the object's footprint on it. `AIZ26_fnc_seat` measures the gap under the object's lowest foot and closes it. Attached things never take damage and never collide with their carrier. |
| Vehicles exploded | The swapped base trucks spawned into each other ("HEMTT Box was destroyed, M977A4 was destroyed") | Every new vehicle, from any spawn, swap or QRF, can't be damaged for its first 8 s. |
| The van was tan, not white | Nobody chose the colour. The camera guessed "white" and the brain repeated it. | A colour word in the spawn description paints the vehicle if it has that paint (`AIZ26_fnc_paint`). Otherwise the result says "NOT white (its looks: …)". The brain is not allowed to name a colour the result didn't confirm. |
| Arrows all pointed north | `AIZ11_fnc_mapDraw` never turned or sized icon markers | Fixed (`setMarkerDir` and `setMarkerSize` for icons). |
| Lines from the player to the task, and clutter | The `directions` tool drew a route marker; the brain added its own markers on top of the current-task marker | There are no route lines. A second marker on the current task is refused. Only two small arrows are drawn, from the last finished task to the current one; nothing is drawn from HQ or the players. |
| No background war | Nothing did it | During an operation, about every 2.5 min with no contact: a distant firefight (1.2 to 2.5 km away, never towards the task), a few far explosions, or a flyby. Flybys use the enemy's own aircraft if its faction has any, otherwise a friendly one (`v026.ambience`, `ambience_every_s`). |
| Plan forces refused "a player can see that spot" | The no-pop-in rule applied at any range | For the designer, controller and twists, a spot seen only from more than 350 m away is built anyway. |

## Config (`v026`)
`ai_accuracy` 0.18, `ai_shake` 0.22, `ai_spot` 0.65, `min_leg_m` 1100, `two_per_leg_m` 2800, `ambience` true, `ambience_every_s` 150.

## Tests
- `tests/test_v026.py`: 15 [SIM] tests.
- Container: the full suite (537 tests) passes, apart from the known environment failures (no DLLs in the container, and the sqflint crash).
- [ARMA] Not verified in game yet. Check in the next playtest:
  - the "Talk to …" action is on the person to meet, and the task finishes only after talking;
  - a diversion shows up half way on each drive;
  - arrows point the right way;
  - the gun sits in the bed;
  - distant fighting can be heard;
  - the AI misses more.

## Not verified / uncertain
- `Sound_BattlefieldFirefight` may not exist in every Arma build. If it doesn't, the fight is faked with far tracer rounds and explosions.
- The bed finder is a ray heuristic. A vehicle whose bed it can't find falls back to the old guess, and the seat check still closes the gap.
- The NPC actions system (companion picks up a weapon, mechanic for a price) is still to do.
