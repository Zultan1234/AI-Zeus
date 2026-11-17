# AI Zeus V023: what changed after the V022 playtest (2026-11-17)

V023 is V022 (one brain, operation file, planned events, honest HQ, memory per player) with these fixes. V020, V021
and V022 are unchanged. Start with `start_v023.bat` and the mission `AI_ZEUS_TEST_ALTIS_V023`.

| What happened in V022 | Cause | V023 |
|---|---|---|
| "Attach" never put the crate in the offroad; Zeus said it was strapped down | The attach tool ignored the keys (V20, V8), matched names near the player, and used the nearest vehicle (a HEMTT). Nothing recorded what was attached | `attach_object` works by key, has `where = bed / roof / back / front / side / under / inside`, asks the game afterwards (`attachedTo`) and only says ATTACHED when verified. An attachment ledger; `attachments` reads the truth; lookups show "V20 is attached to V8, bed". Repeating an attach is allowed |
| The offroad was replaced for no reason | Zeus decided the spawned offroad was not the "plain" one it described | A vehicle given to a player is his: no replace / delete / move away unless he asks |
| Vlachos's truck appeared next to the player | It was spawned at the player's position in the middle of the scene | No pop-in: outside a reply to a player who asked for it, nothing is created at a player's position or anywhere a player can see (the mission checks) |
| The documents "in the car" could not be taken | They were dropped on the ground 15 m away | `place_intel location=<vehicle key> hidden_in="taped under the dash"`: the vehicle gets "Search the Offroad" (hold space at the doors) |
| SQF "Error Missing )" | A query sent several statements inside `( )` | Every multi-statement query runs inside `call { }` |
| The second guard did nothing when his friend was killed | Hold fire ("passive") only ended when Zeus said so | Passive groups turn hostile by themselves when one of them is hit, killed or shot at nearby, and they know who did it |
| "The docks" were a field at the airport ("Terminal") | Zeus had no idea where the map's harbours are | A one-time survey of every named place (docks, industry, fuel, military, airfield, church, hospital, castle, market, lighthouse, power, quarry, stadium), cached in `sites/map_features_altis.json`; `map_features` tool and `feature:docks@Kavala` locations; a story that needs docks moves to a town that has them, and its scenes are put on the real piers |
| Completely lost; Nikos's directions were invented | Objectives were all at the area centre, "Extract to HQ" too; Nikos was told to lead "to the player" | `directions` (real distance, compass, places on the way, route drawn), `mark` (one marker per objective / meeting / rally / extraction, moved and removed, no clutter), guides lead to the real destination with the route drawn, NPCs must use `directions` before explaining the way |
| Objectives completed at once; "Confront Vlachos: done" when meeting Nikos; Vlachos never existed | `reach` completes when a player is inside it at creation; premise and plan objectives paired by order; no kind for meeting or detaining a person | New kinds `meet` and `capture` with real checks; `reach` needs the players to arrive; objectives paired by meaning; extraction at HQ; when the op goes live, people the objectives need but who do not exist are reported to the brain to create |
| HQ refused to repeat the op's own objectives; planned radio lines refused | HQ's knowledge did not include the live operation | HQ knows the live op's story, objectives with places and contacts; planned lines pass |
| An op asked for in chat had no planned events | It used V020's old route | Chat ops are planned like `/op plan` (events and twists), shown, and start when you say "go" |
| The camera only on request | Policy | The brain may also verify with the camera (after attaching, placing, building), at most every 40 s, never in a fight |

## Checks in game
1. Start: console shows `V023: attach by key + ledger | map features ...`. Within a minute: `V023: map survey done - N places, M with real docks`.
2. "Spawn an offroad" then "put a crate in the bed of the offroad": the crate is in the bed; ask "is it attached?" - Zeus answers from `attachments`.
3. Zeus never swaps your vehicle unless you ask.
4. Ask for an operation at the docks: it is in a town with real piers (console: `the operation moves to ...` if needed), the scene is on the piers.
5. Markers: one per objective / meeting point; a guide NPC asked "take me there" walks to the place, and a route line appears.
6. Documents in a vehicle: "Search the <vehicle>" appears at its doors.
7. Passive guards: shoot one; the others react at once.
8. No more "Error Missing )" in the .rpt.
