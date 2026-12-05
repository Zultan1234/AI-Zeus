# EECE 503P: where to find the evidence for each criterion

AI Zeus was built as the project for **EECE 503P** (application path). This page maps each assessment criterion to the evidence in this repository, so a reviewer can check each claim quickly.

**In one paragraph:** AI Zeus is an agentic game master for Arma 3 multiplayer. It replaces the human "Zeus" who runs the game for everyone else: it watches the game, builds operations in real places on the map, plays characters, answers on the radio and helps players on request. It runs next to the game on the host's PC, uses DeepSeek's light model, and speaks through a TeamSpeak bot. It went through 32 agent versions and 4 voice-agent versions in 9 weeks of intensive work (27 Sep – 29 Nov 2026), tested in 33 recorded sessions. The final 4-player session ran 82 minutes, reached debrief with success, and was rated 8.0/10 on average.

**Submission checklist:**

| Item | Where |
|---|---|
| Repository and setup instructions | this repo; [INSTALL.md](../INSTALL.md); [setup and demo video](https://youtu.be/qmvsIQ-y0CE) |
| Demo | [full 1-hour operation with 4 players, with Zeus's decisions explained](https://youtu.be/iZ0Zf4zkaY4) |
| Evaluation suite, tests and results | [EVALUATION.md](EVALUATION.md); `agent/tests/` (195 tests pass for V022–V030); [REVIEW_ADDENDUM.md](REVIEW_ADDENDUM.md) |
| Traces and metrics | [data/](data/); trace examples in section 7 below |
| Failure and security analysis | sections 9–11 below; [DESIGN.md](DESIGN.md#3-the-safety-design) |
| User feedback | [feedback video](https://youtu.be/lUA-0zEvoHc); [data/ratings.csv](data/ratings.csv) |

---

## 1. User and workflow
- **User:** the host of an Arma 3 group game who has no human Zeus (game master).
- **Today's workflow:** one player gives up playing to run the game. He spends hours building the mission in the editor beforehand, then the evening spawning enemies and answering on the radio. Without him, the group plays an empty sandbox map.
- **A real case:** the 29 November group game. Four players asked for an operation, were briefed by the AI general, and played 52 minutes of a mission nobody had to build by hand.
- **What it removes:** one person's evening, plus the hours of preparation in the editor.

## 2. Success and user value
- **Acceptance test for one operation:**
  1. it reaches debrief with success;
  2. every task is completed by the game, not declared by the model;
  3. nothing the players were told was false.
- **What a wrong result costs:** an objective in the sea, a person who doesn't exist, or a task marked done that wasn't. Each breaks the game and the group's trust.
- **Value to players:** an average of 8.0/10 in the final game; one player asked to film a YouTube video once it is polished. See [EVALUATION.md](EVALUATION.md#3-results-of-the-final-version).

## 3. Agentic design
See [DESIGN.md, section 1](DESIGN.md#1-who-decides-what) for who decides what: the model, code, or the human. The README has the architecture diagram and the flowchart.
- **A decision that changed the outcome:** V028 moved operation layout from the model to code. In V027 the model's layout put the first objective about 500 m out to sea, and the operation stalled for 13 minutes. With code-owned layout, sites land in different towns at least 800 m apart, and the final game reached debrief.
- **A simpler design on the same 26 requests:** a rules-only keyword router ties with the agent at 20/26 right on the first try, with no overlap in failures: the rules miss typos and questions, the agent misses existing state. Spelled correctly, the rules would strike the players' own tank, which the agent refused. See [REVIEW_ADDENDUM.md, section 5b](REVIEW_ADDENDUM.md#5b-a-simpler-design-on-the-same-26-requests-criteria-3-and-4).
- **Simpler designs tried on the same task and rejected:** three timed agents (V1), a code-writing pipeline (V3, too slow), and a strict gated kernel (V021, safe but no fun).

## 4. Baseline and test design
- **Baselines:** earlier versions on the same map (Altis), with the same model and the same kind of story:
  - **"the model owns everything":** V1–V011 and V027;
  - **"strict kernel":** V021. It built no operations, every vehicle request gave a quad 80–110 m away, and replies were canned.
- **Version-over-version comparison:** the same story family ("Lost Parcel" / "The Grey Case": a crashed courier van, an informant, a hostage) ran in V024, V025, V027, V028, V029 and V030.
- **Matched baseline run (5 Dec):** the rules-only router on the same 26 requests, inputs and scoring rule ([tools/baseline/rules_baseline.py](../tools/baseline/rules_baseline.py), [data/baseline_rules_2026-12-05.csv](data/baseline_rules_2026-12-05.csv)).
- **Limits, stated honestly:**
  - the developers chose the cases;
  - the playtests were small (1–4 players);
  - there was no held-out set of fresh cases.

  A fair test would be, for example, 10 fresh operation requests per version, all scored with the same acceptance test. See [EVALUATION.md, section 7](EVALUATION.md#7-limits-of-this-evaluation).

## 5. Task completion
Failures included:

| Session | Version | Players | Length | Result |
|---|---|---|---|---|
| 29 Nov | V030 | 4 | 82 min (op 52) | Debrief with success; rated 7–9/10 |
| 29 Nov | V029 | 1 | 58 min (op ~15) | Completed, but too easy |
| 29 Nov | V028 | 1 | 37 min | Lead and building done; the brain crashed on every turn |
| 27 Nov | V027 | 1 | 49 min (op 29) | Completed after manual fixes; a 13-min stall |
| 9 Nov | V020 | 1 | 27 min | 2 ops failed; the 3rd reached debrief with success |
| 8–9 Nov | V018 | 1 | 16 min | Every op failed |

- **The V020 timing audit:** 17 min 36 s from request to a playable operation.
- **Combat in the final game:** 35 kills, 0 players killed by the enemy. That is a finding (the enemy is too weak), not a success.

All sessions: [data/playtests.csv](data/playtests.csv).

**Request-level results, 5 December** (26 requests in 2 sessions, every one scored, raw logs included): 15 correct, 2 correct with the message wrongly blocked, 3 recovered, 2 with an unrequested side effect, 4 not met. Median 9 s to a correct result. See [REVIEW_ADDENDUM.md, section 5](REVIEW_ADDENDUM.md#5-every-request-of-5-december-scored-criteria-5-and-8) and [data/requests_2026-12-05.csv](data/requests_2026-12-05.csv).

## 6. Tools, state and interface
- **Tools:** 123 in V030, listed in [TOOLS.md](TOOLS.md). Arguments are checked before a tool runs. Unknown places are refused, and a refusal says how to fix the request ("REFUSED: … give the place in words").
- **State and memory:**
  - a world registry in SQLite (every unit, vehicle and character);
  - the operation store, a durable state machine: DRAFT → AWAITING_ADMIN → PLANNING → BUILDING → VERIFYING → READY → ACTIVE → DEBRIEF;
  - sitreps every 8 s and a combat journal;
  - per-player memory that lasts between sessions;
  - the owner's `operation.json`, never written during play.
- **What the user sees:**
  - in-game chat;
  - HQ and NPC voices in TeamSpeak;
  - map markers and the briefing;
  - the web dashboard at 127.0.0.1:8765.
- **Malformed model replies:** turned into a recoverable error, never half-parsed; tested in `agent/tests/test_v030_review.py` ([REVIEW_ADDENDUM.md, section 4](REVIEW_ADDENDUM.md#4-malformed-model-replies-criterion-6)).
- **Stale state at a real interface:** in V027 a moved objective kept its old success check at sea. V028 made any move of an objective also move its check.

## 7. Traces and diagnosis
**Raw logs** of four sessions (5 Dec, anonymised, nothing removed): [data/traces/](data/traces/). Three faults are traced there from request to final state. One, a truth-check false positive, was fixed in code (`agent/zeus30/truth30.py`) and retested by replaying the exact trace lines (`TestPlacedIsNotDead`).

Every session writes a timestamped console log with role tags (`DIRECTOR`, `CHAT`, `HQ`, `NPC`, `GAME`, `OP`, `WARN`), a trace of every model call, and a voice log (JSONL).

- **Failure trace (V028):**
  1. The log showed `brain: KeyError: 'deployed'` on every brain turn from the operation's start.
  2. Diagnosis: V028 plans lacked keys that an older component expected.
  3. Fix: V029 normalises plans before use, with a regression test (`test_the_brain_context_with_a_v028_plan` in `agent/tests/test_v029.py`).
- **Failure trace (V027):**
  1. The log line `objective OBJ1 … at [17956, 18343]` (at sea);
  2. a player reported that "the objective is placed at sea";
  3. a 13-minute gap before completion;
  4. fixed by code-owned layout (V028).
- **Success trace (V030):**
  1. a plan "for 4 players (normal): building 13, QRF 10, road home 6";
  2. General Harlan's briefing in the barracks; the players chose "now, loud" and said "move out" at 21:02;
  3. the van lead (6 guards, papers taken);
  4. the hunt across three places in Kalithea;
  5. HQ's QRF warning and the shed cleared (7 defenders);
  6. the checkpoint on the road home;
  7. **debrief with success at 21:54**.

  See [PLAYTEST_V030.md](PLAYTEST_V030.md), which also records where it went wrong (an invented buyer).

## 8. Operating constraints and cost

| Measure | Value |
|---|---|
| Final group game (4 players, 82 min) | 201 model calls; $0.55 by the agent's own count, $0.24 on the bill for the hour of the mission |
| Typical cost | about $0.20–0.55 per hour of play |
| V1 (Claude) vs V2 (DeepSeek) | $0.17 for 19 calls vs $0.014 for 27 calls: about 10× cheaper |
| Voice: speech-to-text | about $0.12 per hour of actual speech |
| Voice: speed | median 1.2 s to first audio, max 8.7 s |
| Model speed | median decision 4.4 s, 90th percentile 21 s |

**Cost per successful operation**, with failed runs counted: $2.10 over 13 operation-era sessions, 4 documented successes, giving **$0.52** ($0.70 strict). Reliability, not price, decides the design. See [REVIEW_ADDENDUM.md, section 1](REVIEW_ADDENDUM.md#1-cost-per-successful-operation-criterion-8).

**Cost-saving decisions:**
- Zeus is text only;
- spoken lines are short;
- a player is transcribed only while his microphone transmits;
- HQ hears only radio transmissions;
- repeated lines are played from a cache;
- simple requests are done by code without a model call;
- prompt prefixes are kept stable, so 87% of input tokens come from the cache.

## 9. Failure handling: failure matrix

| Failure | Seen in | Expected | Actual | Fix and fallback |
|---|---|---|---|---|
| Commands only arrive after alt-tab | V5–V009 | Commands run at once | Arma didn't notice new files while it had focus | A DLL in the game folder reads them directly and resends skipped commands (V010) |
| Objective placed in the sea | V027 | Objective on land | 500 m offshore; the op stalled 13 min | Measured map sites only; moving an objective moves its check (V028) |
| Brain crash | V028 | The brain reacts to events | `KeyError` on every turn | Plans normalised; regression test (V029) |
| Story item made twice | V027 | One van, one case | A second case improvised in a pickup | "One story item = one object" guard (V028) |
| Invented landing | V011 | "Wheels down" only when landed | The helicopter was hovering | Sitreps and a truth gate (V012) |
| Task marked done early | V025 | Done only when really done | "Meet" done after a teleport | Honest tasks: a real talk, travelled arrivals (V026) |
| Voice line cut mid-sentence | V027 | Whole lines | Cut off mid-sentence | A separate short spoken line, played whole (V028–V029) |
| Arma crash | V011 | No crash | A crash in the game's memory allocator | Old command pollers removed |
| Empty dashboard orders | V030 | Orders arrive with their text | Three arrived empty | Cause found (a size cut dropped the order list); not fixed yet |

More failure types and their status: [EVALUATION.md, section 6](EVALUATION.md#6-failure-catalog-what-was-fixed).

## 10. Security and human control
- **Threats:**
  - the model takes a destructive or unapproved action;
  - a player talks the agent into admin-only actions;
  - the voice bot plays to the wrong people;
  - API keys leak.
- **Controls:**
  - an operation is built only after an admin says "go";
  - literal ("god mode") orders come only from the console, the dashboard or listed admins;
  - only the game completes a task, and HQ can't declare an operation over while tasks are open;
  - nothing spawns where a player can see it;
  - duplicate guards;
  - NPCs can't claim actions they have no tool for;
  - the HQ knowledge boundary;
  - the dashboard listens on 127.0.0.1 only;
  - NPC voices are whispered only to players within 10 m;
  - keys live in a git-ignored local file and are never printed.
- **Evidence:**
  - in V030 the guard refused three attempts to restart the last game's story without a request;
  - in V028 a radio check was not taken as an operation request.
- **Tested with safe fixtures:** `agent/tests/test_v030_review.py`. A non-admin's "go", or a false claim to be an admin, approves nothing; an admin's still works. Removing the admin check on purpose makes 5 of these tests fail. See [REVIEW_ADDENDUM.md, section 3](REVIEW_ADDENDUM.md#3-human-control-tested-with-safe-fixtures-criterion-10).
- **Secure by default:** `anyone_can_approve` is off since 5 Dec. With no admins listed, only the console and the dashboard can approve.
- **Residual risk:** turning the open mode back on lets any player in the game approve. The live model can still place markers and give bearings that undo "find it yourselves". See also [DESIGN.md, section 3](DESIGN.md#3-the-safety-design).

## 11. Error analysis and regression
- **Agent (model) mistakes:**
  - invented people and places;
  - repeated stories;
  - talking too much (the general spoke 52 lines);
  - an NPC answering in Hindi.
- **Tool and transport faults:**
  - Arma's file cache (the alt-tab bug);
  - a `params` bug in the building search;
  - the DLL channel not read at start, which took 4 agent starts on 29 November.
- **Data faults:**
  - speech recognition heard Arabic or English as Chinese, Hindi or Romanian;
  - a wrong voice gender.
- **Regression:** the offline tests grew with the fixes, from 19 (V4) to 588 (V020P); 195 cover V022–V030. See [data/offline_tests.csv](data/offline_tests.csv). Failures grouped by consequence (trust / stall / experience) and by fault: [REVIEW_ADDENDUM.md, section 2](REVIEW_ADDENDUM.md#2-failures-grouped-by-consequence-criterion-11).

## 12. Engineering quality
- **Separate parts:**
  - the Python agent (brain, controller, registry, tools);
  - the SQF mission layer (bridge, sitreps, puppets, town life, building fill);
  - the C DLL bridge;
  - the voice agent (TeamSpeak bot and C plugin);
  - the dashboard.
- **Settings:** all in `agent/config.json`, one block per version, each with a `_help` line.
- **Versioned layering:** each version wraps the previous one (`zeus_v030.py` → V029 → … → V020), and old folders were never edited. The cost, as the outside review put it, is that "versions are the architecture". See [DESIGN.md, section 4](DESIGN.md#4-how-versions-were-made-and-checked).

## 13. Reproducibility
- **Setup:** [INSTALL.md](../INSTALL.md) and the [setup video](https://youtu.be/qmvsIQ-y0CE).
- **Offline tests:** from `agent\`, run `python -m unittest discover -s tests -p "test_v0[23]*.py"`, which gives 195 OK. The same command runs in CI on every push ([.github/workflows/tests.yml](../.github/workflows/tests.yml)).
- **Settings and data:** every number links to [data/](data/), and the settings to `agent/config.json`.
- **What can't be reproduced without the game:** live play needs Arma 3, the mods (or the vanilla mission) and players. [PLAYTESTING.md](PLAYTESTING.md) explains how anyone can run a session and send us the logs.

## Course concepts shown
- **Personas:** Zeus, HQ "Overlord", the general, NPCs.
- **Tool use / function calling:** 123 tools.
- **Short- and long-term memory:** sitreps and the journal; player profiles and the operation store.
- **Evaluation and monitoring:** logs, the dashboard, rated decisions.
- **Human in the loop:** admin approval and host nudges.
- **Cost-aware design:** prompt caching, shortcuts, a cheap model.
