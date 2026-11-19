# AI Zeus V024: what changed after the V023 playtest (2026-11-17)

V024 = V023 + these fixes. V020-V023 are unchanged. Start with `start_v024.bat`, mission `AI_ZEUS_TEST_ALTIS_V024`.

| Seen in V023 | Cause | V024 |
|---|---|---|
| Zeus talks too much | Long lines, a "Working on it" after every message, a narrator giving atmosphere hints, a 4-line op briefing | One short sentence per line, details only when asked; "Working on it" only for a real request still unanswered after 12 s; the hint narrator is off; the briefing is 2 lines |
| A map full of markers; future objectives and twists shown | The controller marked every objective without a prerequisite; the mission drew a circle per objective; Zeus added his own; the hostage tool added a task at once | ONE task at a time: objectives are chained, only the current one is marked (red), small arrows show the way so far (grey = done legs, blue = now); other objective circles are hidden; Zeus keeps at most 3 markers of his own; diversions get a "?" or nothing |
| Benny's rescue was announced at the start | hostage_situation always made a task and an HQ call | secret people: hostage_situation secret=true (default outside chat) - no task, marker or call until `reveal_person` |
| "The docks" were in an inland town (Gravia) | the story said docks and "warehouse" (= industry); my V023 area check counted both equally and chose Gravia (industry) | the story's main place wins (docks > airfield > ... > industry), a warehouse never outvotes docks, and the old town name in the story is replaced |
| No travel: everything within 1 km of HQ | no distance rule | the area is 2.5-6 km from HQ; stages 0.8-2 km apart; 2-3 diversions on the way (civilian asking for help, broken car, checkpoint, a bomber where insurgents fit), mostly unannounced |
| Objectives on top of each other | designer positions | objectives at least 180 m apart (moved onto free dry ground) |
| Too many props, camo nets in fields, props on roads | auto-decoration up to 160 objects, 6 times / 30 min; no road check; nets in many sets | decoration capped (40 objects, 2 per 30 min, 400 m apart, cleaned up 10 min after / 800 m away); at most 2 camo nets near the players (extra ones removed out of sight); scenes moved off roads (roadblocks/checkpoints excepted) |
| "Load the crate into the offroad" attached it to the helicopter; then it sat 1 m too high | the old action rule took the nearest vehicle; the "bed" height was a guess; the camera looked from far above | player actions go to the brain (keys, "truck" is never a helicopter); attach v2: any two objects, a spot relative to the carrier (or exact offset), seated on the carrier's real surface by a ray, then two close-up pictures sized to the object (steep from above, and from the side 20-30 deg up) checked by the vision model, which moves it up/down/forward/back/left/right - up to 3 rounds; `nudge_object` for manual fixes |
| Helicopter lands and lifts off at once | after touchdown it was pinned a second late while still told to fly at 60 m | on the ground it is told to fly at 0 m, pinned at once, never allowed to climb while people board or leave (checked every second); flight resumes only on departure |
| SQF "2 elements provided, 3 expected" (aizeus15) | V013's clearSpot returned [x,y] | it returns [x,y,0] |
| SQF "Error Missing ]" (Benny's notebook) | my V023 code wrote quotes JSON-style (\") | SQF strings with doubled quotes everywhere |

## Later (V025): NPCs that act
Companions and locals who DO things - pick up a weapon if they are able to fight, a mechanic who repairs a car for a
price (or under threat), a medic who heals. It needs a capability profile per NPC (fit to fight, skills, price,
courage) decided by Zeus, and action verbs that move the NPC and really do it in the game. Planned as its own version.
