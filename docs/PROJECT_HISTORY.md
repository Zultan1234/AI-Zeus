# AI Zeus for Arma 3: the complete project history (V1 to V030, Voice Agent V001 to V004)

*Compiled on 2 December 2026 from the project notes, build notes, playtest reports, the agents' own console logs, the voice agent log and the final group playtest.*

---

## Contents

1. [What the project is](#1-what-the-project-is)
2. [The project in numbers](#2-the-project-in-numbers)
3. [Master timeline](#3-master-timeline)
4. [Stage 1: tool creation and exploration (V1–V5)](#4-stage-1--tool-creation-and-exploration-v1v5)
5. [Stage 2: basic intelligence, without memory (V006–V011)](#5-stage-2--basic-intelligence-without-memory-v006v011)
6. [Stage 3: memory and state, so it remembers everything (V012–V022)](#6-stage-3--memory-and-state-so-it-remembers-everything-v012v022)
7. [Stage 4: the final versions, patching from playtests (V023–V030)](#7-stage-4--the-final-versions-patching-from-playtests-v023v030)
8. [The voice agent (V001–V004)](#8-the-voice-agent-v001v004)
9. [System architecture: how it evolved and why](#9-system-architecture--how-it-evolved-and-why)
10. [The final agent (V030)](#10-the-final-agent-v030)
11. [The final playtest and its results](#11-the-final-playtest-and-its-results)
12. [Player feedback (YouTube)](#12-player-feedback-youtube)
13. [Conclusion: what was delivered and what was not](#13-conclusion--what-was-delivered-and-what-was-not)
14. [Appendix A: every recorded session](#appendix-a--every-recorded-session)
15. [Appendix B: lessons learned](#appendix-b--lessons-learned)

---

## 1. What the project is

**AI Zeus** is an AI game master for Arma 3 multiplayer. In Arma, "Zeus" is the human player who runs the game for everyone else: he spawns enemies, builds missions, plays characters, answers on the radio and keeps the evening interesting. The goal was to replace that person with software that:

- **watches** the game (where the players are, what they're doing, who is fighting);
- **builds missions**: operations in real places on the map, with objectives, enemies, people to talk to and things that happen on the way;
- **talks**: an HQ radio officer ("Overlord"), a game master in chat ("Zeus") and characters the players meet (NPCs), with voices in TeamSpeak in the final versions;
- **helps on request**: vehicles, kits, an arsenal, attached weapons, teleports, as a human Zeus would;
- **feels like a human player**, not a spawner. The design rule from the start was "less is more".

**How it is built.** A Python program runs on the host's Windows PC next to Arma. It reads the game through Arma's log file (`.rpt`) and acts on the game by sending SQF commands, at first through files and later through a small DLL extension. The "brain" is a set of language-model roles. Claude was used in V1; DeepSeek's light model (`deepseek-flash`) was used from V2 onward. In the last versions a second program, the voice agent, joins TeamSpeak as a bot so that HQ and NPCs can be heard and players can talk to them.

**People.** The owner and developer is Mahdi, in Beirut. Playtesters across the project were mahdi, amsid, AMIR, Phantom, ranee, SnowFox and Face. Claude wrote most of the code and notes; in November a stronger model ("Fable") was brought in twice as an architecture reviewer.

---

## 2. The project in numbers

| | |
|---|---|
| **Duration** | 27 Sep 2026 (V1) to 29 Nov 2026 (V030 group game): about 9 weeks |
| **Agent versions** | 32 folders: V1–V5, V006–V030 (V027 is V027_SPUI), plus V009b and V020P (prototype) |
| **Voice agent versions** | 4 (V001–V004) |
| **Recorded sessions with the game** | about 60 logged sessions; about 25 meaningful playtests |
| **Best player rating** | 8–9 / 10 (ranee, V030, 29 Nov). Before that, 6/10 for V008 and 5/10 for V006 |
| **Offline tests** | 19 (V4) → 123 (V009) → 280 (V012) → 447 (V020) → 588 (V020P) → 577 (V028 suite) + 182 device tests (V030) |
| **Cost of play** | about $0.20–0.55 per hour of DeepSeek; the final 4-player evening cost $0.55 for 82 minutes |
| **Tools exposed to the model** | 107–109 tools at the peak (V017–V020) |
| **Map knowledge** | 4,214 measured places on Altis, 147 named map features, 2,461 hand-made compositions |

---

## 3. Master timeline

| Date (2026) | Version | Stage | Event |
|---|---|---|---|
| 27 Sep | **V1** (Claude) | 1 | First loop: Director, Tactical and Comms agents on Claude Sonnet/Haiku; file bridge; spawns patrols near the player |
| 2–3 Oct | **V2** (DeepSeek) | 1 | Same design on DeepSeek; about 10× cheaper |
| 5–6 Oct | **V3** | 1 | Research build: planner, specifier, matcher and coder, a safe skill language (DSL), an idempotent action ledger. Ran once in Arma (40 min) |
| 6 Oct | **V4** | 1 | Back to V2's fast tool-calling, with atomic skills and a skill generator; chat to HQ restored; the "Telos run" |
| 6–17 Oct | **V5** | 1 | A "human-like" Zeus: direct chat to civilians, HQ on side chat, Zeus in global, `*actions*`, operations with a clock, transport |
| 18–19 Oct | **V006** | 2 | Task board, verifier, task officers, pacing governor, mission designer, HQ persona (Captain Lena Varga). Rated **5/10** |
| 20 Oct | **V007** | 2 | Less is better: quiet radio, duplicate guard, nearby help, encounters on the road, player map markers |
| 23–24 Oct | **V008** | 2 | World registry (SQLite), general tools, god-mode orders, a model router, harsher Zeus. Rated **6/10** |
| 24 Oct | **V009 / V009b** | 2 | Buildings first, ambience officer, hostages and intel; the first DLL bridge (to fix "it only works after alt-tab") |
| 27–28 Oct | **V010** | 2 | Stateless DLL with no mod needed; chat from every player; action rulebook; quick shortcut; 14 skills. 85-min playtest |
| 29 Oct – 2 Nov | **V011** | 2 | Location tools, decoration presets, map drawing, attach anything. Two playtests (63 and 74 min) |
| 3 Nov | **V012** | 3 | "Eyes": sitreps every 8 s, combat journal, truth gate, puppet controller, commander plays, sets. Two playtests |
| 3–4 Nov | **V013** | 3 | Town life, travel twists, promise check, enemies use cover. 57-min playtest |
| 7–8 Nov | **V014** | 3 | 2,461 compositions, site database, screenshot vision, operation record. 55–65-min playtest |
| 8 Nov | **V015** | 3 | Ground awareness, scene manifests, R2T camera attempts (failed) |
| 8 Nov | **V016 / V017** | 3 | AI camera by screenshot crop; friendly Zeus voice. 52-min playtest |
| 8–9 Nov | **V018 / V019 / V020** | 3 | The **operation controller**: a durable SQLite workflow from request to debrief |
| 12–13 Nov | *Fable architecture + review* | 3 | Outside review: "a mission builder with a game master bolted on". New design: ledger, Desk, one gate |
| 13–15 Nov | **V020P** (prototype) | 3 | "Curator" prototype: shadow Zeus, check-ins, prepared moves, action gate; 86% of decisions rated good or acceptable |
| 15–16 Nov | **V021** | 3 | Full rebuild to the Fable spec (ledger, Desk, levels L0–L3, self-test); **per-player memory** added |
| 16–17 Nov | **V022** | 3 | Back to V020's tools with **one brain**, an operation file, planned events and an honest HQ |
| 17 Nov | **V023** | 4 | Attach by key, map features (docks), directions and markers, meet/capture tasks |
| 17–19 Nov | **V024** | 4 | Talk less, one task at a time, secret people, travel and diversions |
| 20 Nov | **V025** | 4 | Diversions owned by code, a building to clear room by room in every op, map janitor |
| 21 Nov | **V026** | 4 | Honest tasks (talk = talk), AI aim 0.18, distant fights, painted vehicles |
| 24–25 Nov | **Voice V001–V003** | 4 | Voice test bench → ElevenLabs NPCs → TeamSpeak bot |
| 25–27 Nov | **V027_SPUI** | 4 | Web dashboard (map, tasks, tokens) and the voice link. Played 27 Nov |
| 27–29 Nov | **V028 + Voice V004** | 4 | Spread-out ops with two leads, the general's briefing, stealth and undercover, NPC whisper within 10 m |
| 29 Nov | **V029** | 4 | Commander briefs in the barracks, the hunt (3 possible places), TFAR radio, ACE layer |
| 29 Nov (evening) | **V030** | 4 | Group-sized operations, QRF, find-it-yourselves, false guide, fresh stories. **Final group game: 4 players, 82 min, rated 8–9/10** |

---

## 4. Stage 1: tool creation and exploration (V1–V5)

**27 September to 17 October.** Can a language model drive Arma at all? Stage 1 built the plumbing (how to get information out of Arma and commands into it) and tried several ways of organising the "mind".

### V1: the first loop (27 Sep)
- **Built:**
  - `zeus_companion.py` with three agents: a **Director** (Claude Sonnet, every 45–90 s), a **Tactical** agent (Claude Haiku, every 10–20 s) and **Comms** (Haiku, under 2 s).
  - SQF scripts in the mission (`aizeus_actions`, `aizeus_world`, `aizeus_events`, `aizeus_tactics`…).
- **Transport (proven here and used for weeks):**
  - Python writes numbered `cmd_N.sqf` files, and the mission polls and runs them (this needs `-filePatching`).
  - Results come back as `diag_log` lines in the `.rpt`, which Python tails.
- **Playtest:** solo, about 30 min (01:46–02:16), 19 model calls, **$0.17**.
  - The Director spawned small RHS patrols out of sight 500–700 m from the player and routed them toward him.
  - It worked, but it was expensive for so little play.
- **Learned:** the loop is possible, but Claude Sonnet per cycle costs too much for a hobby game.

### V2: DeepSeek (2–3 Oct)
- **Changed:** the same three-agent design on DeepSeek, plus `spawn_unit` and `change_arsenal`.
- **Playtest:** 27 calls for **$0.014**, about 10× cheaper per call.
- **Decision:** stay on DeepSeek's light models. This held to the end of the project.

### V3: the research build (5–6 Oct)
- **Changed:**
  - A full "skill" architecture: **planner → specifier → matcher → coder**.
  - A **restricted skill language** (no raw SQF), validation, a simulator.
  - An **idempotent action ledger** inside the mission, so a retried command never spawns twice.
  - Separate checks for "did it run" and "did it achieve the goal".
- **Playtest:** 6 Oct, 16:30–17:10 (40 min) in Arma, 349 trace stages, 13 planner calls, 9 coder calls.
  - It worked technically and mostly decided to **wait**.
- **Learned:** too slow and too indirect for live play. The idempotent ledger idea came back weeks later (V018, V020P, V021).

### V4: fast again, with skills (6 Oct)
- **Changed:**
  - Back to V2's fast Director / Tactical / Comms tool-calling.
  - Skills became tools: atomic and general only, generated on demand by a "SkillSmith" with validation.
  - **Players can talk to HQ again** (any chat → Comms).
  - `@zeus <order>` in game; orders persist until completed; identical actions within 90 s are refused.
- **Playtest:** the "Telos run", about 43 min, 62 calls, $0.11.
- **Results:** it worked, but many problems were noted and became V5.

### V5: a Zeus that behaves like a person (6–17 Oct)
- **Changed:**
  - **Who talks:**
    - direct chat goes to the civilian next to you (within 15 m);
    - side/group chat goes to HQ;
    - global chat goes to Zeus;
    - `*action*` is judged like a tabletop game master.
  - **Tools:** `place_units` in towns, `set_objective`, helicopter/car **transport**, timed operations, push-ups, attachments, "gut-feeling" hints.
- **Playtest:** ~31 min, 45 calls, $0.09; the first real live test of chatting with NPCs.
- **Results that drove V006:**
  - comms froze unless you alt-tabbed to the console;
  - HQ promised "engineers behind you" that never came;
  - the helicopter landed in a city.

**Stage 1 outcome:**
- A working bridge, a role split (game master / HQ / NPCs) that lasted to the end, and the choice of DeepSeek.
- The key lesson: the model **says** things the game never did. Every later stage fights that.

---

## 5. Stage 2: basic intelligence, without memory (V006–V011)

**18 October to 2 November.** Make the agent capable: real tasks that are checked in the game, a mission designer, characters, a radio officer with personality, many tools. Each game started from nothing. There was no durable memory of the operation, of earlier games or of what the agent had already promised. The SQLite "registry" (V008) listed what existed in the world; it did not carry intent or history.

### V006 (18–19 Oct)
- **Built:**
  - a **task board** and a **verifier** that measures jobs in the game (distance, landed, who's aboard, alive);
  - **task officers** (plan → act → verify → fix, 2 attempts);
  - a **pacing governor**;
  - a **mission designer** (one creative call writes a 2–4 phase plan);
  - HQ became **Captain Lena Varga, callsign Overlord**;
  - `send_support` (a real truck drives in), a site finder for landing zones;
  - QuickEdit turned off (clicking the console used to freeze everything).
- **Playtest:** 19 Oct, 46 min (plus two short runs). Rated **5/10**.
- **Problems:** a second medic was sent; too much at once; HQ overloaded the radio.

### V007 (20 Oct): "sometimes less is better"
- **Built:**
  - a duplicate guard;
  - **nearby help** (the closest friendly medic walks over instead of a truck from far away);
  - anyone within earshot answers direct chat;
  - **encounters** on the road;
  - player map markers usable as locations;
  - **quiet radio** (30 words max, 45 s of quiet between unsolicited calls, silence in contact).
- **Playtest:** 20 Oct, 61 min.
- **Problems:**
  - engine callouts ("Contact!") reached HQ;
  - slow replies;
  - growing context;
  - the Little Bird needed 8 tasks;
  - hallucinated world state ("refugees by the well").

### V008 (23–24 Oct)
- **Built:**
  - a **world registry** in SQLite: every squad, vehicle and character with a description and state, and agents may only mention what's in it;
  - `lookup`;
  - general tools (`spawn_vehicle`, `spawn_units`, `set_properties`, `teleport`, `find_class`);
  - a **model router** per role;
  - **god-mode** operator orders;
  - comms batching (2.5 s);
  - a compressed comms context;
  - harsher Zeus with `smite`;
  - Zeus texts like a human ("u", "wym").
- **Playtest:** 24 Oct, 62 min, 135 calls, $0.25. Rated **6/10**, the best score for a month.
- **Notes:** "the enemy layout was good, but locations and immersion were weak"; a "commander base" in the middle of a field.

### V009 and V009b (24 Oct)
- **V009 built:**
  - **buildings first** (`find_building`, `garrison_building`);
  - an **ambience officer** with decoration templates and limits;
  - `hostage_situation` with **hold-space** to free;
  - `place_intel` on tables;
  - `set_pylons`, `set_environment`, `player_state`, `arsenal_box`, `civilian_order`;
  - **cost rules:** an order over $0.02 is told "over budget", over $0.045 is dropped to a wishlist;
  - thinking only for new orders.
- **V009b built:** the first **@AIZeus DLL**, because Arma did not see new command files while the game had focus. The bug was never the console; it was Arma's file cache.
- **Playtests:** six short connection tests (1–7 min each) on 24 Oct.

### V010 (27–28 Oct)
- **Built:**
  - a **stateless DLL** in the game folder: no mod, with four delivery channels at once and resend;
  - chat from **every** player reaches the agent;
  - a **rescue flow** (blindfold, task, the hostage follows and boards);
  - an **action rulebook** (`actions.json`: same situation, same answer);
  - a **quick shortcut** (simple requests done by code in ~1 s, $0);
  - a **tactics officer** (LAMBS);
  - **14 skills** (convoy, road ambush, IED, minefield, mortar team, sniper team, QRF, HVT, downed aircraft…).
- **Playtest:** 28 Oct, **84 min**, 204 calls, $0.25, with amsid.
- **Results:**
  - good: **no more alt-tab problem**;
  - problems: an `allowGetIn` crash, a plain-civilian hostage op, objectives marked clear too early, slow helicopter moves.

### V011 (29 Oct – 2 Nov)
- **Built:**
  - location tools;
  - decoration v3 presets (27 compositions);
  - a **map drawer**;
  - attach anything;
  - fuzzy enemy counts;
  - a Greek culture guard for Altis;
  - surrender by talking;
  - a mission without RHS.
- **Playtests:**
  - 1 Nov: 63 min, 253 calls, $0.52 (mahdi and AMIR);
  - **2 Nov: 74 min**, 164 calls, $0.24 (mahdi and a second player).
- **What worked:** the DLL was solid all session; the Telos assault; an intel chain; a diversion; a QRF; freeing a prisoner; a smite warning on a team-killer.
- **Problems:**
  - **Arma crashed** (`tbb4malloc`). The suspects were ~10,800 "script not found" warnings from old importers still polling.
  - The building search was broken (a SQF `params` bug), so "buildings first" never actually ran.
  - A helicopter **hovered** while HQ said "wheels down".
  - Names were wrong: "Yannis" spawned as "Petros", so for 20 min the NPC said "I'm not Yannis".
  - **Invented enemies:** empty vehicles counted as hostile.
  - **Zeus kept asking about "Amir"**, a leftover from the previous day's memory file.

**Stage 2 outcome:**
- The agent could build and run small operations, help players and play characters.
- But every agent (Director, HQ, officers, designer) held only its own slice of the truth.
- With nothing durable owning "what is really happening", the big failures were all of one kind: **saying things that were not true**.

---

## 6. Stage 3: memory and state, so it remembers everything (V012–V022)

**3 to 17 November.** Give the system a memory and a single source of truth: eyes that report the real state every few seconds, a journal of what happened, durable records of operations and promises, and finally memory per player that lasts between sessions. This is also where the architecture was questioned and rebuilt twice.

### V012: the eyes (3 Nov)
- **Built:**
  - **Sitreps** every 8 s (each player's place, building, vehicle seat, view, health, activity; empty vehicles are "parked").
  - A **combat journal** (every kill with weapon and range, "he never saw it coming").
  - A **truth gate** that stops invented enemies and false "wheels down".
  - A **puppet controller** for NPCs (follow, lead, board, hands up…; an NPC may only promise to move once it is really MOVING).
  - A **commander** giving enemy groups plays (bound, flank, ambush, hunt, fall back) based on what they know.
  - **12 sets** with posed people and manned guns.
  - Named people at spawn, operation types, a twist deck.
  - **Clean memory** at every game start (the "Amir" fix).
  - Helicopters really land.
  - 280 offline tests.
- **Playtest 1:** 3 Nov, ~20–28 min.
  - The eyes "passed the players' test".
  - But text answers were never sent, a second helicopter was spawned, it did a touch-and-go landing, and the briefing promised things that didn't exist.
- **Playtest 2:** 3 Nov, **45 min** (mahdi and amsid). No crash.
  - Worked: puppets boarded the helicopter, which landed properly; the journal; bearings.
  - Problems:
    - "two captives" promised but never made;
    - a camp built *inside* a ruined house;
    - the roadblock was a squad in the middle of Gravia;
    - enemies standing in the open (8 killed in 30 s);
    - two different hostages both called "Dimitris".

### V013 (3–4 Nov)
- **Built:**
  - sets on clear ground with scattered props;
  - **town life** (walkers, market, café, police, animals, sounds, panic);
  - twists on the way;
  - quick requests limited mid-operation;
  - a **promise check**;
  - **enemies use cover** (dig in, bound cover to cover);
  - one story person = one entity;
  - an HQ exclusion zone of 600 m.
- **Playtest:** 4 Nov, **57 min**, 122 calls, $0.18 (mahdi and amsid).
- **Problems:**
  - a player joining counted as a death;
  - "big white house" taken from a class name;
  - a posed worker who would not move;
  - the RHS faction failed;
  - a large op that was slow and silent;
  - the bridge flapping between channels.

### V014 (7–8 Nov)
- **Built:**
  - **2,461 compositions** (ZEC/ALiVE, Eden imports) with `build_scene` (fit, verify, repair, guards);
  - a **site database** of measured places;
  - **screenshot vision** (DeepSeek image input);
  - an **operation record** with a promise check against it;
  - NPC claims made real;
  - action verification;
  - pacing ("quiet = hold");
  - mod factions (`set_faction`);
  - passive/parley enemies;
  - a kart course.
- **Playtest:** 8 Nov, **55–65 min**, 120 calls, $0.32 (mahdi and amsid).
- **Worked:** the bridge stayed stable; factions; a checkpoint scene; the Telos fight; a crash-site twist.
- **Problems:**
  - the designer crashed (no brief);
  - a bunker scene clipped through Telos;
  - guards ended up under barracks;
  - 10 vision looks were wasted on the host's own view;
  - vehicles were swapped into walls.

### V015 (8 Nov)
- **Built:**
  - **ground awareness:** scene manifests (what each structure is, its floors, the ray-probed tops of towers);
  - guards posted like a human Zeus would (on guns, tower tops, bunker top floors);
  - a post-spawn unit check;
  - whole-footprint placement (no clipping);
  - a compound-scale area map;
  - `place_vehicle` inside / under / along;
  - `replace_vehicle`.
- **The R2T camera:** a custom DLL tried to read Arma's render-to-texture. It was tested 5 times and **never delivered a usable picture**, so it was abandoned.
- **Sessions:** 9 short technical runs on 8 Nov.

### V016 and V017 (8 Nov)
- **V016 built:** the **AI camera**: the mission shows a small framed picture-in-picture box for about 1 s, and the agent screenshots and crops it. Placements are then checked visually ("CAMERA CHECK").
- **V017 built:** a friendly Zeus voice; replies always reach the game; locations accept short keys; two looks per request.
- **Playtest (V016):** 8 Nov, **52 min**, 73 calls, $0.09, solo.
- **Results:**
  - the camera worked (it caught a bad move);
  - an op deployed;
  - an NPC defector.
- **Problems:**
  - Zeus was rude;
  - replies were lost after "asking command";
  - a chat op request stalled for 20 min;
  - the story's landmarks didn't match the ground (a church 250 m off; a baker who was never made).

### V018, V019, V020: the operation controller (8–9 Nov)
- **V018 built:** operations became a **durable SQLite workflow** (`ops_v018.db`), each step tracked and idempotent:
  - request → idea → approval ("go") → plan;
  - binding to real landmarks and characters;
  - tracked jobs;
  - verification before READY;
  - a briefing from verified facts;
  - live play → debrief.
  - Also: an outbox with receipts, a claim guard, objective predicates.
  - 434 tests.
- **V018 playtest:** 16 min, solo. **Every op failed:**
  - a "bakery" was made a mandatory landmark;
  - a session-wide model-call limit hit;
  - a status question started a new op.
- **V019:** fixes from that session. One 6-min run.
- **V020:** a hotfix (an op hung in PLANNING).
- **V020 playtest:** 9 Nov, **27 min**.
  - Two ops failed ("the story needs a water tower and there is none"; a composition with no spot).
  - The third went ACTIVE and reached **DEBRIEF success**.
  - The later audit measured **17 min 36 s from request to playable, and 2 min 42 s from launch to debrief**.

### The architecture review by Fable (12–13 Nov)
The owner had an outside architect (the Fable model) audit V020 against a "human Zeus" requirements list. The verdict:

> "V020 is a mission builder with a game master bolted on. vNext is a game master that can also build missions."

**Seven root causes** were found:
1. Truth has no owner.
2. Initiative has no owner: seven timers can each add content.
3. The operation is a build pipeline, not play.
4. Meaning is carried by free text.
5. HQ knows what the Director tells it.
6. Exactly-once is assumed over a transport that delivers at least once.
7. "Versions are the architecture" (`class Tools(Tools18 … Tools12)`, four ways to place enemies, six spot finders).

**Proposed design:**
- one event-sourced **Ledger**;
- one gate (the **Desk**) that grants every change and every line;
- stateless model "judgement calls" returning typed intents instead of tool calls;
- knowledge projections for HQ;
- operations as a small verified core plus optional content.

**A second review** (13 Nov) kept the core ideas but changed three rules:
- the gate must exist **inside the mission** too;
- the model must look regularly (scheduled **check-ins** and **prepared moves**), or the design is "passive by construction";
- build a **prototype first**, inside a copy of V020.

### V020P: the curator prototype (13–15 Nov)
- **Built (P0, copy and isolate):**
  - a copy of V020 with every legacy decider off;
  - a scenario with a base at the airport, the village of Kalithea and four enemy groups;
  - epoch and restart detection;
  - 496 tests.
  - A 13-min isolation soak showed 0 unexplained changes.
- **Built (P3a and P3b, shadow Zeus):**
  - a situation report every 10 s;
  - an assessor (phase, quiet time, stand-down when players are having fun);
  - the Desk with six vetoes;
  - DeepSeek check-ins with five read-only queries;
  - prepared moves;
  - host markers (`/fun`, `/boring`, `/good`, `/bad`).
  - It **thought but sent nothing**.
- **Sessions:**
  - 15 Nov, 22 min (phase read right for ~18 of 22 min);
  - 15 Nov evening (13 model calls, $0.012, about $0.02/hour; decisions p90 13 s).
- **Owner ratings:** 6 of 7 decisions good or acceptable (**86%**), 0 unsafe.
- **Good:** a drone-intel suggestion came 1 minute before the owner typed `/boring`.
- **Bad:** the model invented a motive ("waiting for the transport").

### V021: the full rebuild (15–16 Nov)
- **Built:** to the Fable spec (documents D1–D12, about 40 pages):
  - a new `gm/` package;
  - a mission-side **action gate** (id, epoch, expiry, tags);
  - an **automatic in-game self-test** that licenses acting levels **L0–L3**;
  - a census that stops all acting if anything unexplained appears;
  - HQ with a knowledge boundary;
  - Zeus "Word" lines;
  - population of the home area;
  - 13 V020 tools re-admitted through the gate.
- **Also studied:** recordings of **human Zeus sessions on YouTube** were analysed (`V021_vs_HUMAN_ZEUS_VIDEOS`, Amendment A). This produced rules such as telegraphing danger, one sourced warning per fight, no respawn on cleared ground, "tell before travel" and an endgame where HQ talks most.
- **Added during the build:** **per-player memory**, one file per player with every line exchanged and a running summary, which survives restarts.
- **Sessions:** 8 sessions on 16 Nov (5–20 min each; the 14.5-min report: self-test passed A–E, levels L1→L3, 24 model calls, $0.006).
- **Results:**
  - Very safe: nothing duplicated, nothing popped in.
  - But very limited: every vehicle request made a quad 80–110 m away, Zeus's replies were canned ("Noted."), and **no operations** (work packages WP9–WP13 were never built).
- **The owner's decision:** the strict kernel was correct but too slow to grow into a fun game.

### V022: one brain (16–17 Nov)
- **Design decision:** go back to V020's architecture, which "had the tools and the thinking", and keep what V021 taught.
- **Built:**
  - **One brain** (`zeus22/brain.py`): a single queue for player chat, operator orders, planned events, game events and pacing checks, and one model call per item with the full toolset. Voices are tools (`gm_say`, `radio`, `npc_say`), not agents. "Asking command" is banned; Zeus *is* the brain.
  - **`operation.json`:** an operation file the owner edits (briefing, Zeus behaviour, players, difficulty, HQ intel sources).
  - **A plan made before play**, with 4–8 **planned events** (trigger, what, telegraph, what HQ learns), so the same plan runs the same way every time.
  - **HQ knows only what HQ knows**, with `release_intel` and a named source.
  - **Player memory** kept from V021.
  - **The rules from the human-Zeus videos.**
- **Playtest:** 17 Nov, **33 min**, 56 calls, $0.11, op "The Terminal Ledger".
- **Problems:**
  - "attach" said "strapped down" but never attached;
  - "the docks" were a field at the airport;
  - objectives completed at once;
  - a person in the story never existed;
  - SQF syntax errors in queries.

**Stage 3 outcome:**
- The agent gained durable truth: sitreps, a journal, a registry, an operation store, player memory, an operation file and plan files.
- It also went through the project's biggest architecture debate.
- The working answer was **one brain with full tools, plus durable state and code-owned checks**, rather than either many agents or a strict kernel.

---

## 7. Stage 4: the final versions, patching from playtests (V023–V030)

**17 to 29 November.** The architecture was settled: V022's one brain on V020's tools and V018's controller. Each version now fixed what its last playtest showed. Bigger pieces were added around it: travel and diversions, close-quarters buildings, a dashboard, voice in TeamSpeak, briefings, the hunt, radio and ACE. Nothing here makes the agent perfect, but by the end it is usable and fun to play with.

### V023 (17 Nov)
- **Built:**
  - attach by key, with an **attachment ledger** (it says "ATTACHED" only when the game confirms);
  - a vehicle given to a player is his (no surprise swaps);
  - **no pop-in** anywhere a player can see;
  - documents hidden *in* a vehicle;
  - passive guards react when one of them is shot;
  - a **map-feature survey** of 147 named places (docks, churches, fuel…);
  - `directions` with real distance and compass;
  - one marker per objective;
  - new task kinds `meet` and `capture`;
  - HQ knows the live operation;
  - the brain may use the camera, at most every 40 s.
- **Playtest:** 17 Nov, **40 min**, 55 calls, $0.22, solo.
- **Problems:**
  - Zeus talked too much;
  - the map was cluttered;
  - Benny's rescue was announced at the start;
  - "docks" ended up in an inland town;
  - everything was within 1 km of HQ.

### V024 (17–19 Nov)
- **Built:**
  - one short sentence per line, and a 2-line briefing;
  - **one task at a time**, with arrows;
  - **secret people** (no task or marker until revealed);
  - an operation area **2.5–6 km** from HQ, stages 0.8–2 km apart, **2–3 diversions** on the way;
  - decoration capped at 40 objects;
  - attach v2 seated by ray, with close-up camera checks (up to 3 rounds);
  - helicopters pinned on the ground while boarding.
- **Playtest:** 19–20 Nov, **46 min**, 76 calls, $0.32 (mahdi and amsid).
- **Problems:**
  - the op waited 9 minutes because "go" was filtered as an Arma radio callout;
  - "the story needs a warehouse" failed the op twice;
  - no diversions;
  - no CQB;
  - the map was still cluttered.
- **Also:** this was the first "courier van / Lost Parcel" story. It returned in V027–V030.

### V025 (20 Nov)
- **Built:**
  - **diversions owned by code** (stranded civilian, checkpoint, ambush, IED, livestock, wreck, patrol, bomber) on the road ahead, out of sight, only while players travel;
  - **every op has a building to clear room by room** (men on every floor, two walking between rooms);
  - a map janitor (at most 8 AI markers);
  - "go" works for anyone;
  - a missing landmark is dressed instead of failing;
  - `give_kit`;
  - HQ learns what the players did;
  - `/note`.
- **Playtest:** 20 Nov, **22 min**, 55 calls, $0.32 (mahdi and Phantom), "The Grey Case", **34 kills**.
- **Problems:**
  - "Meet Kostas" was marked done after a teleport;
  - "recover the case" completed by intel taken 2 km away;
  - "bring the case home" completed when a player respawned;
  - no diversions (the drive was too short);
  - the AI was too accurate;
  - the gun on the truck floated.

### V026 (21 Nov)
- **Built:**
  - **honest tasks:** "meet" needs a real talk (a "Talk to…" action), search/intel must happen near the task, and arrivals must be travelled (no respawn or teleport);
  - **every journey of 1.1 km or more gets a diversion**, at the halfway line across every road;
  - **AI accuracy 0.18**, shake 0.22, spotting 0.65;
  - the truck bed found by rays;
  - 8 s of invulnerability for new vehicles;
  - vehicle colours really painted;
  - map arrows turned correctly;
  - **distant firefights and flybys** every 2.5 min.
- **Playtest:** none recorded; V026 was the base for the dashboard and voice work.

### V027_SPUI: dashboard and voice link (25–27 Nov)
- **Built:**
  - a **web dashboard** at http://127.0.0.1:8765:
    - a map drawn from the game;
    - tasks, players, characters and objects;
    - tokens and $ by role;
    - the voice bot's status;
    - a command chat for operator directives;
  - voice rules: spoken lines ≤ 12 words, Zeus never voiced, voice routing (Overlord → HQ, near a civilian → that NPC).
- **Playtest:** 27 Nov, **49 min** (op 13:49–14:18, 29 min), 55 calls, $0.21, solo with voice, "Operation Lost Parcel".
- **Problems:**
  - elements placed by compass offsets from the town centre, so OBJ1 was 500 m out to sea;
  - a moved objective kept its old success check, so the op stalled 13 min;
  - a phase fired on a timer, out of order;
  - **~35 enemies plus props for one solo player**;
  - two brains answering one moment;
  - voice lines cut mid-sentence;
  - shot at in a civilian car.
- **The owner's direction (it shaped the rest of the project):**
  - spread the op out;
  - give players choices (two leads);
  - no doubles;
  - confirm everything exists;
  - a general's briefing;
  - building clearing is a big part of every op;
  - don't tune for one op.

### V028 (27–29 Nov)
- **Built:**
  - **Leads, then a final site:**
    - an action lead and a people lead, in different towns ≥ 800 m apart;
    - either one reveals the final site, which is a building to clear.
  - **Measured spots only** (no compass offsets).
  - **One enemy budget from the player count.**
  - **Built only when unlocked:** phases advance on progress, never on a timer.
  - Every part built is checked in the game.
  - Truth rules: only the game completes a task, story items exist once, a radio check is not a request, `operation.json` is never written during play.
  - **General Harlan's briefing** (spoken in TeamSpeak, written on the map).
  - **Time and approach choices:** now / dusk / night, loud / stealth / **undercover**.
  - NPC voices heard only within **10 m**.
- **Playtest:** 29 Nov, 01:19–01:56 (**37 min**), solo with voice, "The Beer I Owe", 29 calls, $0.04.
- **Good:**
  - the layout spread out as designed;
  - the people lead worked end to end (locals pointed the way, an NPC led to the informant);
  - the final building played well (Benny freed, followed, boarded);
  - the general spoke in his own voice.
- **Bad:**
  - **the director brain crashed on every turn** (`KeyError: 'deployed'`), so HQ was late and there were no reactions;
  - the informant was named "Mahdi" (the player);
  - automatic decoration still ran;
  - the general said only "Listen up." (the line was cut).

### V029 (29 Nov, afternoon)
- **Built:**
  - the director crash fixed;
  - no player names for NPCs;
  - no decoration at operation sites;
  - **the commander briefs in person in the barracks** (he waits until everyone is in the room, briefs, takes questions; **"move out"** starts the op);
  - **the hunt:** three possible buildings in a town, decoys with papers, a getaway car, and the target at the last place checked;
  - short map tags;
  - the hostage inside the cleared building;
  - **TFAR:** HQ hears only radio transmissions;
  - **ACE layer** (medical, zip-tied captives, ACE interactions, defusable IEDs, an ACE Arsenal at HQ);
  - NPC honesty (they can't claim to pick things up).
- **Playtest:** 29 Nov, 16:25–17:23 (**58 min** session), solo, "The Grey Case".
- **Results (they shaped V030):**
  - The operation was **over in about 15 min**: 9 enemies planned for one player, no QRF, the target marked on the map at once, and the informant walked the player to the door.
  - The player cleared the building with 8 kills in about 80 s.

### V030 (29 Nov, evening): the final version
Built from the owner's notes after V029; see sections 10 and 11. In short:
- group-sized enemies with a **QRF** and a **checkpoint on the road home**;
- **find it yourselves** (search circles, no target marker, NPCs describe but don't point);
- **fights on the roads** and at most one signposted IED;
- a **false guide** and **unreliable locals**;
- **a new story every time**.

**Played the same evening with four players:** 82 min, rated **8–9/10** by ranee.

---

## 8. The voice agent (V001–V004)

The voice agent is a separate program (`Voice_Agents\`) that lets players **hear** HQ and NPCs and **talk** to them by voice. Zeus stays text-only by design, to save tokens.

| Version | Date | What it is | Key details |
|---|---|---|---|
| **V001** | 24 Nov | **A test bench:** speech-to-text, text-to-speech and a "tone agent" | DeepSeek ASR and TTS. The tone agent picks a male or female voice and the emotions, and rewrites the line to be *spoken* (pauses, stammers). Audio effects (pitch, formant "head size", rasp, breath, tremolo, reverb, a radio channel with hiss and squelch). 14 tests |
| **V002** | 24 Nov | **Talk to an NPC** with a microphone | NPCs on **ElevenLabs Flash v2.5** (a real voice per NPC, the cheapest model); HQ on DeepSeek TTS with a radio filter. A tiny cached NPC prompt (last 3 exchanges, ≤ 50 tokens). Lines ≤ 12 words. Mood sets voice settings for free. Every line cached. Latency split into hearing, thinking and voice |
| **V003** | 25 Nov | **The TeamSpeak bot**, with agent V027 | A second TeamSpeak 3 client with a custom C plugin (`aizeus_tsbridge`) that **listens per player** and **injects speech into its mic**. A player is transcribed only while his mic transmits (~$0.12 per hour of speech). Routing: "Overlord" → HQ, near a civilian → that NPC, "Zeus" → ignored, other chatter → a filter that keeps ≤ 2 facts per player. Dashboard: heard and said lines, credits |
| **V004** | 27 Nov | **Spatial NPC voice and whole lines**, with V028–V030 | An NPC is heard **only by players within 10 m** (TeamSpeak whisper to exactly them). Lines are short, **played whole**, never overlapping. An API-24 plugin build for TeamSpeak 3.5.x |

### Hard-won TeamSpeak lessons
- Two TeamSpeak 3.5.3 clients on one PC share one registry setting for where their config lives. A helper batch file switches it for 20 s while the bot starts (`START_BOT_TEAMSPEAK.bat`, admin), then switches it back.
- **TFAR mutes the bot** locally because it isn't in the game. Each player unmutes it once per session.
- TFAR integration (V029): the mission reports every radio key press, so HQ hears only radio transmissions on the HQ net.

### Measured in the final game (V030 + V004)
- 837 voice events in 82 min: 687 heard, 150 spoken (108 ElevenLabs, 39 radio voice, 3 from cache).
- **Median time to first audio: 1.2 s** (max 8.7 s).
- ~8,400 characters of ElevenLabs.
- Problems: the speech recognition often heard Arabic or English as Chinese, Hindi or Romanian, and an NPC once answered in Hindi. One NPC got a female voice, and a player muted him.

---

## 9. System architecture: how it evolved and why

### 9.1 The final shape (V030)

```
 Arma 3 mission (SQF, on the host)                 Python agent (Agent_V030)                 Voice agent V004
 ---------------------------------                 ---------------------------              ----------------
 chat hook, events, sitreps (8 s),   --.rpt-->     senses: RptTail, Eyes, WorldState,       TeamSpeak bot client
 combat journal, heartbeat                         registry (SQLite), map features,          + C plugin: per-player
                                                   sites (4,214), compositions (2,461)        listening, mic injection,
 command importer (0.2 s)           <--DLL---      ONE BRAIN (zeus22 brain, DeepSeek)         NPC whisper (10 m)
   aizeus_x64.dll in game folder                     - one queue: chat, orders, events      DeepSeek ASR / TTS (HQ)
 puppet controller, commander plays,                 - tools: gm_say / radio / npc_say      ElevenLabs (NPCs)
 dig-in, town life, CQB fill,                        - ~109 game tools                         |
 hunt, QRF, diversions, ACE / TFAR                 operation controller (zeus18, SQLite)  <-- heard text routed to
 layers (aizeus29 / 30)                              - plan (V028 layout + V030 budget)        HQ / NPC / filter
                                                     - leads -> hunt -> CQB -> QRF -> home   <-- spoken lines out
                                                   code-owned: diversions, QRF, checkpoint,
                                                     honest tasks, guards, budgets, no pop-in
                                                   truth guards: HQ knowledge, promise check,
                                                     NPC honesty, duplicate / arsenal guards
                                                   memory: per player, comms context, op files
                                                   dashboard (127.0.0.1:8765)
```

### 9.2 The main design questions, and the answer each stage gave

| Question | Stage 1 | Stage 2 | Stage 3 | Stage 4 (final) |
|---|---|---|---|---|
| **How do commands reach Arma?** | Numbered SQF files, polled (needs `-filePatching`) | Files kept stalling while Arma had focus ("alt-tab bug") → @AIZeus mod DLL (V009b) → **stateless DLL in the game folder, no mod** (V010) | Same DLL; resend of skipped commands; the V021 gate added id, epoch and expiry | DLL plus file fallback, resend. Stable for the last 3 weeks |
| **How does the agent see the game?** | `diag_log` events | Same, plus the registry (V008) | **Sitreps every 8 s, combat journal** (V012), map features, site DB, compositions, AI camera (V016) | All of it, plus the ACE/TFAR mod probes |
| **Who decides?** | 3 agents on timers (Director, Tactical, Comms) | Director + HQ + Zeus + NPC roles + task officers + designer + governor | Controller (V018) → kernel/Desk proposal (Fable) → strict gate (V021) → **one brain** (V022) | One brain; operations run by the controller; code owns diversions, QRF, checkpoint and task checks |
| **Where is the truth?** | Agent notes in `zeus_memory.json` | Task board + registry, each agent with its own slice | Sitreps, journal, OpStore, operation record; the Fable "one ledger" idea; V021 ledger | Registry + controller + plan files + `operation.json` (never written in play) + player memory |
| **How is lying prevented?** | Not at all | Verifier for tasks; "promise only real tasks" | Truth gate, promise check, claim guard, HQ knowledge boundary (V021/V022) | All of those, plus NPC honesty, "only the game completes a task", travelled arrivals, story items exist once |
| **Memory** | Notes carried between games (caused "Amir") | None durable | Clean start (V012) → **player memory** (V021–V022) | Player memory, comms memory, the last 6 ops to avoid repeating stories (V030) |
| **Cost control** | Claude → DeepSeek | Cost rules per order; thinking only for new orders; skip idle cycles | Stable prompt prefixes (caching), bounded queries | **~$0.40/hour** for 4 players; voice lines ≤ 12–26 words; Zeus text-only |

### 9.3 The big architecture turns, and why each happened

1. **V3 → V4: research purity → speed.**
   - V3's planner/specifier/matcher/coder chain was correct and safe but far too slow for live play.
   - V4 went back to direct tool calls.
   - *Lesson:* a live game punishes latency more than it rewards elegance.
2. **V009 → V010: the alt-tab bug was Arma, not Python.**
   - Commands only arrived after alt-tabbing, because Arma doesn't see new files while the game has focus.
   - Two versions went into fixing the console before the real cause was found. A DLL reading the files directly solved it for good.
3. **V011 → V012: the agent needed eyes.**
   - Most bad lines came from not knowing the world (empty cars counted as enemies, a hovering helicopter called landed).
   - Sitreps and the journal reduced lying far more than prompt rules did.
4. **V018: operations as a durable workflow.**
   - Big operations kept failing half-built.
   - A SQLite state machine with idempotent jobs made them recoverable, but slow (17 min to playable in the audit).
5. **Fable review → V020P → V021 → V022: the two-week architecture detour.**
   - The review was right about the root causes (no owner of truth, no owner of initiative, overlapping versions).
   - The strict kernel built from it (V021) was **safe but not fun**: a quad 100 m away, canned replies, no operations.
   - V022 kept the lessons (one decider, an HQ knowledge boundary, player memory, tags, facts first) and went back to the tools that worked.
   - *Lesson:* correctness has to grow out of a playable system, not replace it.
6. **V025–V030: move story-critical things from the model to code.**
   - Each time the model was trusted with something structural (when a diversion fires, whether a task is done, where the target is), it went wrong in play.
   - So code took ownership one piece at a time: diversions (V025), honest tasks (V026), layout and budgets (V028), the hunt (V029), the QRF and road home (V030).
   - The final playtest confirmed the pattern: **what code owned worked; what the model improvised drifted.**

---

## 10. The final agent (V030)

### Where it is
| What | Path |
|---|---|
| Agent | `...\Project\Project\Agents\Agent_V030` (`zeus_v030.py`, `zeus30\`, `start_v030.bat`) |
| Mission | `Documents\Arma 3\mpmissions\AI_ZEUS_TEST_ALTIS_V030.Altis` (and `..._V030_FRIENDS.Altis`, used in the group game) |
| Voice | `...\Voice_Agents\Voice_Agent_V004` (`start_voice_v004.bat`, choice 1) |
| Dashboard | http://127.0.0.1:8765 |
| Tests | `python3 -m unittest discover -s tests -p 'test_v0[23]*.py'`: **182 OK** |

The agent is a stack of layers: `zeus_v030.py` → V029 → V028 → … → V022 (one brain) → V020 (tools, controller, eyes). Models: `deepseek-flash` for every role, with thinking on only for the director.

### What V030 does in a session
1. **At base:**
   - Zeus (global chat) answers players and spawns what they ask for: vehicles, kits, attachments, the ACE Arsenal.
   - Duplicate guards stop a second arsenal or a second commander.
2. **Asking for an operation:**
   - Chat, console or the dashboard makes **one** plan.
   - It is sized from the request ("for 4 people", "hard") or the live player count, minimum 4.
   - The story model sees the last 6 operations and must make something different.
   - The idea is shown; "go" builds it.
3. **The briefing:**
   - General Harlan waits in a barracks room until everyone is there, briefs in his own voice (whispered in TeamSpeak), takes questions and records the choices (time: now/dusk/night; approach: loud/stealth/undercover).
   - **"Move out"** starts the op.
4. **Leads:** two leads in different towns:
   - an action lead (search a vehicle, with a fireteam on guard);
   - a people lead (an informant who talks only when treated decently);
   - each is shown as a 350 m search circle, never the exact spot.
5. **The hunt:**
   - Three possible buildings in the target town, under one orange "Search" circle.
   - Decoys hold papers; a getaway car may lead to the real place.
   - Clues describe real, measured things ("a 2-storey house on the north side of <town>, near the church").
   - **"Target"** appears only when a player is there.
6. **The building:** a stronghold cleared room by room (13 men for 4 players, spread over the floors), with the hostage or target inside.
7. **QRF:**
   - When a player is within 150 m, HQ warns: *"Intercepted radio: they're calling for help in <town> - trucks coming from the <direction>."*
   - Trucks of up to 8 men drop off 350 m short and assault.
8. **The road home:** HQ reports a checkpoint on the road; go round it or through it.
9. **On every journey:**
   - Diversions (up to 8 per op), about half of them fights (an enemy checkpoint, a roadside ambush, a bait car).
   - At most one IED per op, always signposted.
   - Distant firefights and flybys for atmosphere.
10. **People who confuse you:**
    - a **false guide** (50% of ops) leads players into an ambush and runs;
    - about 30% of ordinary locals are unreliable (they guess and exaggerate, but never invent buildings).
11. **Debrief:** HQ closes the op when the game says every task is done.

### Settings that matter (`config.json → v030`)
| Setting | Value | Meaning |
|---|---|---|
| `players_default` / `difficulty` | 4 / normal | Group size and difficulty when the request doesn't say |
| `qrf` / `qrf_delay_s` / `wave_home` | true / 45 / true | QRF after the warning; checkpoint on the road home |
| `search` / `search_circle_m` | true / 350 | Search circles, no target marker |
| `fight_share` / `mines_per_op` | 0.5 / 1 | Share of road fights; IEDs per op |
| `false_guide_chance` / `unreliable_locals` | 0.5 / 0.3 | Traitor chance; share of unreliable locals |
| `fresh_story` / `recent_ops` | true / 6 | A clean story per request; how many past ops to differ from |
| `v026.ai_accuracy` | 0.18 | Enemy aim (with shake 0.22, spotting 0.65) |

### Known limits of the final agent (from the last playtest)
- **Old stories leak back.** The chat brain still remembers past operations ("The Grey Case", the courier van, "Kostas") and passes them into new requests. The fresh-story fix only cleans the plan's own input.
- **The live model can undo the hunt.** HQ and the director can still drop markers and give exact bearings.
- **The plan doesn't always create the story's key person**, so the brain invents one, sometimes twice.
- **The enemy is too easy:** aim 0.18 plus an armed Humvee.
- **The QRF** can come from the players' side, and a truck can get stuck.
- **The IED is announced by the director, not by code**, so it can be skipped.
- **Dashboard orders can arrive empty.**

---

## 11. The final playtest and its results

**Saturday 29 November 2026, 20:52–22:14 (Beirut).** Agent V030, mission `AI_ZEUS_TEST_ALTIS_V030_FRIENDS`, with RHS, ACE (no medical) and TFAR. Voice Agent V004 in TeamSpeak.

| | |
|---|---|
| **Players** | mahdi (host), ranee, SnowFox; Face joined at 21:33 |
| **Operation** | "The Second Man in the Van": 21:01 ready, 21:02 move out, **21:54 debrief: success** (52 min) |
| **Free play** | about 20 min after the debrief |
| **Cost** | **$0.55** DeepSeek, 201 calls; ~8,400 ElevenLabs characters |
| **Stability** | No crash. The director worked all session. Setup took 4 agent starts (20:05–20:52) before the fast bridge was read |
| **Combat** | 35 kills (ranee 16, mahdi 13, SnowFox 4, Face 2); **0 players killed by the enemy**; 22 of 35 enemies "never saw it coming" |
| **Voice** | 687 heard, 150 spoken; median 1.2 s to first audio |

### What happened
1. **20:53–21:00, at base:**
   - The guard correctly refused three attempts to restart last game's story without a request.
   - On request, Zeus spawned and killed three US Army riflemen so players could take their kits, then dropped a kit box at each player's feet.
   - The duplicate guard pointed players to the ACE Arsenal instead of making a second one.
2. **21:01, the briefing:**
   - Plan "for 4 players (normal): building 13, QRF 10, road home 6".
   - General Harlan briefed in the barracks; SnowFox chose "now, loud"; "move out" at 21:02.
3. **21:02–21:17:** kitting up. Zeus fuelled a HEMTT, then spawned two RHS Humvees (M2 and Mk19) and checked them with the camera.
4. **21:18–21:21, the van lead:** 6 guards killed in under a minute at 230–330 m; SnowFox took the papers. The second lead (Athira) was never visited.
5. **21:23–21:30, the hunt and the building:**
   - A herd crossed the road.
   - The hunt picked 3 places in Kalithea; the real one was a large metal shed.
   - HQ's **QRF warning** came at 21:28; two trucks left at 21:29.
   - The shed was cleared (7 men, 27–44 m).
6. **21:31–21:36, the QRF:**
   - One truck got stuck; the other was ordered by the operator to attack, and mahdi killed all four of its men with the M2.
   - Face joined; Zeus teleported him to the squad and gave him an M249 kit and a TFAR radio.
7. **21:37–21:46, the buyer: where it broke.**
   - The plan had no buyer, so the director invented "Vangelis" at the docks and **marked** them.
   - Face shot Vangelis at 1 m.
   - The operator ordered "turn the fisherman into the buyer", so a second man, "Stavros", was invented on the Cape Zefyris track, with a marker and exact bearings.
   - Both denied being the buyer. Players: "why did he say he wasn't the buyer?"
8. **21:44–21:53, home:**
   - HQ reported the **checkpoint on the road home** (6 men), which was wiped out.
   - Extra waves ordered by the operator (a truck, a convoy, a boat, a landing party) never reached the players.
   - A **signposted IED** was placed but **not announced**.
   - Stavros boarded the Humvee and was brought home.
9. **21:54, debrief:** success. mahdi then shot Stavros inside HQ.
10. **21:57–22:14, sandbox:**
    - court martial, push-ups;
    - Apaches, an A-10, an offroad with an MG;
    - **all vanilla vehicles at base replaced with RHS**;
    - **three Mk19s attached inside the UH-1's gunner doors** over three tries ("it's better than what you can attach in game");
    - two Apaches crashed into each other ("three metres of sky");
    - the feedback round at 22:00.

### Scorecard: what V030 promised
| V030 promise | Result |
|---|---|
| Enemies sized for the group (4 players: 13/10/6) | ⚠️ Planned correctly; only 7 in the building (the shed had one floor); QRF partly arrived; checkpoint ✓ |
| A new story every time | ❌ The Grey Case again (via the chat brain), with three civilians named Kostas |
| Search circles, final site unmarked, "Target" only on arrival | ⚠️ The code did this; HQ and the director's own markers and bearings undid it |
| NPCs describe and don't point | ⚠️ Not tested (informant skipped); the invented NPCs just denied everything |
| QRF warning, then trucks from the far side | ⚠️ Warning ✓; trucks came from the players' side; one got stuck |
| Checkpoint on the road home, announced | ✅ |
| About half the diversions are fights | ❓ Only 2 were seen (a herd, an IED) |
| At most one IED, signposted **and** announced | ⚠️ Signposted, not announced |
| False guide (50%) | ❓ Didn't happen this run |
| ACE Arsenal; no extra boxes; no second commander | ✅ (sometimes too strict) |

**About 3 clear passes, 5 partial, 1 fail and 2 untested.**

### What went well
- **Zeus as a sandbox game master.** Kits, vehicles, aircraft, attachments with camera checks, teleporting a late player in, swapping vehicles to RHS, the jokes. It played like a human Zeus, and it's what players praised most.
- **The operation's structure held:** briefing → lead → hunt → close-quarters clearing → QRF → checkpoint on the road home → debrief. It lasted **52 minutes**, against 15 the game before.
- **The guards worked:** no second commander, no duplicate arsenal, no pop-in, HQ says only what it could know, radio rate limits.
- **Voice:** fast, distinct voices for the general and NPCs, HQ only on TFAR radio.
- **Cost and stability:** $0.55 for four players over 82 minutes, with no crash.

### What went wrong
1. The story repeated.
2. Two "brains" (the plan and the live model) wrote the story, so the buyer was invented twice.
3. Markers and bearings from the live model undid "find it yourselves".
4. Too easy: 35 kills, 0 player deaths.
5. The QRF came from the near side, and a truck got stuck.
6. The IED wasn't announced.
7. Three dashboard orders arrived empty.
8. Speech recognition mixed up languages; one NPC had a female voice; the general talked too much (52 lines).
9. The single-arsenal guard blocked a small ammo box in the field.

---

## 12. Player feedback (YouTube)

**Video:** [Feedback on Zeus AI](https://youtu.be/lUA-0zEvoHc), channel *eece340*, uploaded 29 November 2026. The feedback round was recorded in game at 22:00, at the end of the V030 session. The players stood against a wall and answered in turn. YouTube blocked automated access to the video page, so its description and length could not be read here. The lines below come from the voice agent's transcript of the same moment.

| Player | What they said |
|---|---|
| **ranee** | "I think it's good, but it needs to be a little polished because some things are glitched, as you saw." When asked for a rating out of 10, "knowing it's AI doing everything": **"Eight or nine out of ten. It's really cool, especially the comments."** |
| **SnowFox** | "The voice is nice." Later: "If you polish it a little bit, put the right mods, I can make a video." And: "That's funny… you need to polish it and then we'll make a video on YouTube." |
| **Face** | Asked whether he could command Zeus by voice (no, only HQ and NPCs). Muted one NPC whose voice sounded female. Typed in game: "delete the general, he is yapping too much". Reacting to the attached guns: "Oh yeah! Damn, that's cool." His spoken rating was not captured by the microphone. |
| **mahdi** (host) | "This is good, man." About the attachments: "That's nice. It's not bad actually… It's better than what you can attach stuff in game." |

**Summary of the feedback:**
- The players had fun and rated it highly.
- The **comments** (Zeus's humour) and the **voices** stood out most.
- Everyone said the same thing about the rest: **it needs polish**. There are glitches, and the story didn't always make sense.

---

## 13. Conclusion: what was delivered and what was not

**The original goal:** an AI that replaces a human Zeus. It watches, steps in rarely, builds missions, talks through HQ and NPCs, feels like a human player, and follows "less is more".

### Delivered
- **A usable, playable AI game master.** A group of four played a full evening with it; the one recorded rating was 8–9/10.
- **On-demand game-master help** that is as good as a human Zeus and faster at some things (kits, vehicles, attachments, swapping a whole motor pool to RHS).
- **Full operations in real places on the map:** briefing, leads, a hunt, room-by-room clearing, a QRF, a road home and a debrief, lasting about an hour.
- **Voiced HQ over TFAR radio and talking NPCs** in TeamSpeak, with ~1 s response and spatial (10 m) NPC voices.
- **Honesty guards** that stop most lies about the world.
- **A dashboard** that shows the operation, the map, the people and the cost.
- **Cheap and stable:** about $0.40 per hour, with no crashes in the last sessions.

### Not delivered (the problem that remains open)
- **A story that stays coherent when players go off script.** When the plan and the live model both own parts of the operation, the story drifts: invented people, moved markers, repeated stories.
- **A real challenge:** the enemy is too weak.
- **A guaranteed "find it yourselves"**, while the live model can still place markers.
- **True memory without leakage:** remembering past games also brings their stories back.

All of these share one root: **where code owned something, it worked; where the language model improvised structure, it drifted.** The project moved more and more ownership into code with each version. The final step, letting the model only *word* and *react* while code owns every story fact, was never finished.

**Verdict:** the agent is not perfect and it doesn't fully solve the problem we set out to solve: a fully autonomous Zeus whose operations stay coherent. But it is **usable and fun to play with**. As a sandbox Zeus it delivered; as an operation designer it half-delivered. As a one-person project built in nine weeks, it is a reasonable place to stop.

---

## Appendix A: every recorded session

Times are local (Beirut). Durations come from the agent's console logs and session journals. Costs are DeepSeek only.

| Date | Version | Time | Length | Calls | Cost | Players | Notes |
|---|---|---|---|---|---|---|---|
| 27 Sep | V1 | 01:46–02:16 | ~30 min | 19 | $0.17 | mahdi | Claude Sonnet/Haiku; patrols spawned near the player |
| 2–3 Oct | V2 | — | ~35 min | 27 | $0.014 | mahdi | DeepSeek; 10× cheaper |
| 6 Oct | V3 | 16:30–17:10 | 40 min | 13 planner + 9 coder | — | mahdi | Skill DSL; mostly waited |
| 6 Oct | V4 | 17:31–18:14 | ~43 min | 62 | $0.11 | mahdi | "Telos run" |
| ~17 Oct | V5 | 23:06–23:38 | ~31 min | 45 | $0.09 | mahdi | First NPC chat; problems → V006 |
| 19 Oct | V006 | 01:06–01:53 | 46 min | — | — | — | **5/10** |
| 19 Oct | V006 | 23:40–00:05 | 7 + 14 min | — | — | — | Short runs |
| 20 Oct | V007 | 00:19–01:20 | 61 min | — | — | — | "Less is better" fixes |
| 24 Oct | V008 | 00:03–01:06 | 62 min | 135 | $0.25 | — | **6/10** |
| 24 Oct | V009 / V009b | 22:39–23:46 | 8 runs, 1–7 min | — | — | — | Alt-tab / DLL tests |
| 28 Oct | V010 | 00:21–01:45 | **84 min** | 204 | $0.25 | mahdi, amsid | No alt-tab problem |
| 1 Nov | V011 | 00:16–01:19 | 63 min | 253 | $0.52 | mahdi, AMIR | — |
| 2 Nov | V011 | 21:45–23:01 | **74 min** | 164 | $0.24 | mahdi + 1 | Arma crash at the end |
| 3 Nov | V012 #1 | 00:27–00:56 | 28 min | 48 | $0.07 | mahdi, amsid | Eyes passed |
| 3 Nov | V012 #2 | 00:57–01:41 | 45 min | 125 | $0.20 | mahdi, amsid | No crash; promises without content |
| 4 Nov | V013 | 18:34–19:32 | 57 min | 122 | $0.18 | mahdi, amsid | Town life, kart course |
| 8 Nov | V014 | 23:55–01:01 | 55–65 min | 120 | $0.32 | mahdi, amsid | Scenes, factions |
| 8 Nov | V015 | 14:11–17:59 | 9 runs | 23 | $0.03 | mahdi | R2T camera attempts (failed) |
| 8 Nov | V016 | 21:35–22:28 | **52 min** | 73 | $0.09 | mahdi | AI camera works |
| 8–9 Nov | V018 | 23:52–00:08 | 16 min | 19 | $0.03 | mahdi | Every op failed |
| 9 Nov | V019 | 00:21–00:27 | 6 min | 3 | — | mahdi | — |
| 9 Nov | V020 | 00:39–01:07 | 27 min | 46 | $0.06 | mahdi | 2 ops failed, 1 → DEBRIEF success |
| 14–15 Nov | V020P | several | 13–22 min each | 13 | $0.012 | mahdi | Shadow Zeus; 86% good/acceptable |
| 16 Nov | V021 | 19:30–00:45 | 8 runs, 5–20 min | 24 (one run) | $0.006 | mahdi | Self-test passed; no operations |
| 17 Nov | V022 | 18:29–19:03 | 33 min | 56 | $0.11 | mahdi | "The Terminal Ledger" |
| 17 Nov | V023 | 22:40–23:21 | 40 min | 55 | $0.22 | mahdi | First travel/marker fixes |
| 19–20 Nov | V024 | 23:54–00:40 | 46 min | 76 | $0.32 | mahdi, amsid | "Lost Parcel"; "go" filtered |
| 20 Nov | V025 | 22:01–22:23 | 22 min | 55 | $0.32 | mahdi, Phantom | "The Grey Case", 34 kills |
| 27 Nov | V027_SPUI | 13:29–14:18 | 49 min (op 29) | 55 | $0.21 | mahdi | "Lost Parcel", voice on |
| 29 Nov | V028 | 01:18–01:56 | 37 min | 29 | $0.04 | mahdi | "The Beer I Owe"; brain crashed |
| 29 Nov | V029 | 16:25–17:23 | 58 min (op ~15) | 57 | $0.22 | mahdi | "The Grey Case" |
| **29 Nov** | **V030** | **20:52–22:14** | **82 min (op 52)** | **201** | **$0.55** | **mahdi, ranee, SnowFox, Face** | **"The Second Man in the Van"; rated 8–9/10** |

---

## Appendix B: lessons learned

1. **Truth before talent.** The most common failure in every stage was the AI *saying* something the game never did. Eyes (sitreps, journal) and code checks fixed far more than prompt rules did.
2. **Code owns structure; the model words and reacts.** Diversions, task completion, layout, enemy budgets, the hunt and the QRF all worked once code owned them. Things left to the model drifted.
3. **Latency beats elegance in a live game.** V3's careful pipeline and V021's strict kernel were both correct, and both too slow or too limited to be fun.
4. **Don't fix the wrong layer.** The alt-tab bug took two versions on the console before it turned out to be Arma's file cache.
5. **Memory cuts both ways.** Without it, Zeus forgets players. With it, old notes come back as new questions ("Amir") and old stories as new operations (the Grey Case).
6. **Less is more, and it has to be enforced.** Every version that allowed it put too many enemies, markers, props and radio lines in. Caps, budgets and "one task at a time" had to be written into code.
7. **Players love the sandbox side.** The highest praise was for the comments, the voices and the on-demand help, not the operation design.
8. **Test with real players early.** Solo tests missed what four players found in one evening (too easy, a confusing story, voices).
9. **Keep every version.** A new folder per version, with old ones untouched, made it safe to try radical changes (V021) and come back (V022).
10. **Cheap models are enough for this game** when the structure is in code: about $0.40 per hour for four players on `deepseek-flash`.
