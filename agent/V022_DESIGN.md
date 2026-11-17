# AI Zeus V022: one brain, planned operations, honest HQ

V022 goes back to V020's architecture, which had the tools and the thinking. It adds what V021 taught us. V020 and V021
stay untouched; V022 lives in `Agents/Agent_V022` and `mpmissions/AI_ZEUS_TEST_ALTIS_V022.Altis`.

## 1. What we keep, drop and add

| From | Keep | Why |
|---|---|---|
| V020 | All 109 tools, the Director's tool loop and world model, V018's operation pipeline (idea, real-place binding, build, verification, objectives, debrief), compositions and sites, transport, vision ("look"), NPC dialogue, town life | They worked in game |
| V020 | **Drop:** the Director and Chat agent as two separate deciders, `forward_to_zeus` / `ask_director` ("asking command"), task officers deciding on their own, the random twist deck | Two minds contradicted each other; Zeus said "asking command" |
| V021 | Player memory (one file per player, summary every 20 lines) | Zeus remembers each player |
| V021 | HQ knowledge boundary: HQ says only what HQ could know | The old HQ gave information willy-nilly |
| V021 | Lost command files are re-sent | The game skipped one file now and then |
| V021 | Tracking of what was placed (tags) and the "facts first, no invented motives" rule | Fewer hallucinations |
| Videos | Telegraphing, one warning in a fight, no respawn on cleared ground, guidance when asked, "Negative" without a lecture, endgame where HQ talks most, texture ahead of players | What players rated good or bad |

## 2. One brain

`Brain` (zeus22/brain.py) is the only thing that decides. Everything goes into one queue:

- players' chat for Zeus (global) or HQ (side/command): the brain answers and acts in the same turn;
- operator orders (console `/z ...` or in-game `@zeus ...`);
- planned events and twists that fall due (from the plan file);
- game events (contact, casualties, objective done, transport news);
- a pacing check every few minutes during an operation.

One model call with V020's full tool set per item (or batch of chat lines). Voices are **tools**, not agents:
`gm_say` (Zeus), `radio` (HQ), `npc_say` (people). NPC small talk and pilot radio still use V020's chat code; they
do not decide anything.

If an answer needs work, the brain says it at once in Zeus's own words: **"Working on it, give me a moment."** Zeus is
the brain: "asking command", "checking with Zeus", "forwarding" are refused by the speech tools.

## 3. The operation file you edit: `operation.json`

```json
{
  "name": "Operation Night Ferry",
  "briefing": "Short briefing of the operation (what, where, why). Zeus may update it during the op.",
  "zeus_behavior": "How Zeus should behave: tone, strictness, how much help, how chatty...",
  "players": "mahdi solo, infantry, RHS",
  "difficulty": "normal",
  "twists": "normal",
  "hq_intel_sources": ["intercepted radio", "locals", "patrol reports", "drone"],
  "plan_file": "operations/night_ferry.plan.json"
}
```

- `briefing` and `zeus_behavior` go into every brain call.
- When the brain changes the briefing during play (tool `update_briefing`), it is written back to the file with the
  time and the reason, so you can see what changed.

## 4. The plan, made before play: `operations/<name>.plan.json` (+ `.plan.md`)

`/plan` makes it from the briefing, once. `/op start` runs it. The same plan runs the same way on every try, so we can
improve one operation step by step. You can edit the plan file by hand.

A plan has:

- **premise**: title, area (a real town), story, objectives (with prerequisites and fallbacks), characters;
- **design**: V020's designer output (real measured sites, compositions, forces); the binder still checks the map;
- **hq_knows**: what HQ is allowed to know at the start (briefing facts, risks such as "mines reported off the roads");
- **events**: 4 to 8 planned events and twists, each with:
  - `when`: a trigger (`after_min`, `objective_done`, `players_near`, `quiet_min`, `after_contact`, `players_at_base`);
  - `what`: an order in plain words that the brain carries out with the tools;
  - `telegraph`: how players can learn of it first (dangerous things must be telegraphed);
  - `hq_learns`: what HQ may say about it, and from which source (or nothing);
  - `kind`: pressure, information, choice, atmosphere, relief, twist, endgame.

Variety is required: every plan has at least one twist that changes the plan, one civilian or atmosphere event, one
relief or help event and one endgame event. Sources: V020's tools (encounter, road_ambush, ied, qrf, convoy,
mortar_team, downed_aircraft, hostage_situation, hvt, civilian_life, defend, transport, set_environment, nearby_help).

## 5. HQ knows only what HQ knows

HQ's knowledge = the plan's `hq_knows` + intel released with a source (`release_intel`, budgeted) + what players
reported on the radio + what HQ ordered itself. A `radio` line that states enemy positions, numbers or movement is
refused unless that matches HQ's knowledge; the brain is told what HQ knows and may release intel instead. Zeus
(global) is the game master and can talk about the game freely, but never invents facts about the world.

## 6. Rules from the videos (enforced in prompts and, where possible, in code)

1. Telegraph anything that can kill before it is seen (mines, IEDs, distant fire): risk note or a visible sign first.
2. One sourced warning per fight when a group the players have not seen closes in; never late.
3. Nothing new appears on ground the players cleared in the last 15 minutes.
4. A player who asks "what now?" always gets guidance.
5. A short "Negative" is fine; with a real need, offer one real alternative.
6. Busy players (organising vehicles, markers, talking) are left alone.
7. Never create anything in view of players. Armed things at least 300 m away.
8. Promise only what exists; never describe a person or thing that was not created.
9. The endgame is where HQ talks most: extraction, a late task or a last push.

## 7. Memory per player

`memory/players/<name>.json`: what was said both ways, facts, a running summary. The brain sees the card of every
player who speaks to it and of everyone in the session.
