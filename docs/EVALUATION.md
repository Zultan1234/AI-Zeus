# Evaluation: how we measured AI Zeus, and what we found

## Contents
1. [What we were trying to achieve](#1-what-we-were-trying-to-achieve)
2. [Evaluation method](#2-evaluation-method)
3. [Results of the final version](#3-results-of-the-final-version)
4. [Results over time](#4-results-over-time)
5. [Requirements check](#5-requirements-check)
6. [Failure catalog: what was fixed](#6-failure-catalog-what-was-fixed)
7. [Limits of this evaluation](#7-limits-of-this-evaluation)
8. [How to repeat the measurements](#8-how-to-repeat-the-measurements)

---

## 1. What we were trying to achieve

**Goal:** replace the human Zeus, the player who gives up his evening to run an Arma 3 session for everyone else, with an AI that watches the game, builds operations, plays the characters and helps on request.

**Success criteria we set:**
1. A group can play a **whole evening** with it, and rates it well.
2. It builds a **complete operation** on its own, in real places on the map.
3. It **doesn't lie**: it only says something happened if the game confirms it.
4. It **runs live**: answers fast enough for play, and doesn't crash.
5. It is **cheap**: well under a dollar per hour of play.

## 2. Evaluation method

We used six kinds of evidence. Every number in the README comes from one of them.

| # | Method | What it measures | How it was done |
|---|---|---|---|
| 1 | **Playtests in Arma** | Does it work in the real game? | 33 recorded sessions, about 24 hours, solo and with 2–4 players. After each one we wrote playtest notes (what worked, what broke) that became the next version's to-do list. [data/playtests.csv](data/playtests.csv) |
| 2 | **Player ratings** | Is it fun? | After a session, each player rated it out of 10 and said what was good and bad. The final round was recorded on video ([feedback video](https://youtu.be/lUA-0zEvoHc)). [data/ratings.csv](data/ratings.csv) |
| 3 | **Log analysis** | What really happened, second by second | The agent writes a console log, a trace of every model call, a combat journal and an operation database (SQLite); the mission writes Arma's `.rpt` log. After each game we compared what the AI **said** with what the game **recorded**: kills, task completions, timings, tokens, cost. |
| 4 | **Rated AI decisions** | Are its decisions good? | In the V020P prototype, the AI ran in "shadow" mode next to the host: it decided but didn't act. Each decision went into a review sheet and the host rated it good, acceptable, bad or unsafe. Pass line: 70% good or acceptable. [data/decision_review_v020p.csv](data/decision_review_v020p.csv) |
| 5 | **Version scorecards** | Did a version deliver what it promised? | Each version's notes listed its goals. After the playtest, each goal was checked against the logs and marked passed, partial, failed or not triggered (README, section 1). |
| 6 | **Offline tests** | Does the code still do what it should, without the game? | Python unit tests with a fake game. They run in seconds and caught regressions between versions. [data/offline_tests.csv](data/offline_tests.csv) |

Other methods used along the way (shadow mode, replaying real logs, fault injection, the automatic self-test) are described in [DESIGN.md, section 4](DESIGN.md#4-how-versions-were-made-and-checked). A table of real failures with expected and actual behaviour and the fix (a failure matrix) is in [COURSE_EECE503P.md, section 9](COURSE_EECE503P.md#9-failure-handling-failure-matrix).

We also compared the AI's behaviour with **human game masters** from four recorded operations ([HUMAN_ZEUS_VIDEOS.md](HUMAN_ZEUS_VIDEOS.md)), and kept a **failure catalog** of every kind of problem seen (section 6).

**How cost was measured:** the agent counts the tokens of every model call (input, cached input and output) and prices them; we also checked the DeepSeek billing page. The two differ: the agent's own estimate for the whole 82-minute final session is $0.55 (list prices, every call including setup), while the billing page showed $0.24 for the hour of the mission. We quote both.

## 3. Results of the final version

Final game: **29 November 2026**, Agent V030 + Voice Agent V004, 4 players, RHS + ACE + TFAR. All values: [data/final_session_v030.csv](data/final_session_v030.csv).

| Criterion | Result | Verdict |
|---|---|---|
| A whole evening, rated well | 82-minute session; ratings 8.5, 7 and 8.5 out of 10 (average **8.0**) | ✅ met |
| A complete operation on its own | "The Second Man in the Van": briefing, two leads, the hunt, building, QRF, road home, **debrief success** after 52 minutes | ⚠️ met, but the host nudged it a few times |
| Doesn't lie | Tasks completed only by the game; no duplicate commander or arsenal; but two "brains" invented the buyer twice and the live model's markers undid "find it yourselves" | ⚠️ mostly |
| Runs live | No crash; median decision 4.4 s (90th percentile 21 s); voice 1.2 s median to first audio | ✅ met |
| Cheap | $0.24 on the bill for the hour of the mission ($0.55 by the agent's own count for 82 minutes) | ✅ met |

**What players said** (from the feedback round): it's fun and impressive; the **comments** and the **voices** were the highlights; it needs polish; **awareness of what is happening** in the game is the main thing holding it back.

**What went wrong:** the story repeated an earlier game's; too easy (35 enemies killed, 0 players killed by the enemy); the QRF came from the players' side and a truck got stuck; the IED wasn't announced; three dashboard orders arrived empty; speech recognition mixed up languages; the general talked too much.

## 4. Results over time

| Version | Date | Measured result |
|---|---|---|
| V006 | 19 Oct | rated **5/10** |
| V008 | 24 Oct | rated **6/10** |
| V018 | 9 Nov | every operation failed to build |
| V020 | 9 Nov | 1 of 3 operations completed; 17 min from request to a playable operation |
| V020P | 15 Nov | **86%** of rated AI decisions good or acceptable (6 of 7), 0 unsafe |
| V029 | 29 Nov | operation over in about 15 min (target marked at once, too easy) |
| **V030** | **29 Nov** | **52-minute operation, debrief success, 8.0/10 average** |

**Other measurements along the way:**

| Measure | Value | Source |
|---|---|---|
| Reading one chat line (no thinking) | 1.2–2.4 s | V020P, 15 Nov |
| One decision with up to 5 read-only game queries (thinking on) | 90th percentile 13 s, max 15.9 s | V020P, 15 Nov |
| Game phase read correctly by code rules alone | about 18 of 22 min | V020P |
| Unexplained changes in the 13-min isolation test | 0 | V020P |
| Strict kernel, 14.5-min run | 24 calls, $0.006 | V021, 16 Nov |
| Request to playable operation | 17 min 36 s | V020 audit |
| Operation length | about 15 min (V029) → 52 min (V030) | playtests |
| Voice listening cost | about $0.12 per hour of speech | Voice V003 |
| Final-game voice | 687 lines heard, 150 spoken, about 8,400 ElevenLabs characters | V030 + Voice V004 |

Offline tests grew from 19 (V4) to 588 (V020P). The tests for the final line of versions (V022–V030) are 182, all passing.

## 5. Requirements check

Before the architecture review we wrote down what a good human Zeus does (12 requirements). This is our assessment of the final version against them, based on the final game's logs.

| # | Requirement | V030 | Evidence |
|---|---|---|---|
| R1 | An attentive game master, not just a mission generator | ⚠️ | Runs the game and helps on request, but needs host nudges |
| R2 | Watches all the time, steps in only when needed | ⚠️ | Sitreps every 8 s; still sometimes misses what is happening (player feedback) |
| R3 | Semi-realistic and relaxed; players may joke around | ✅ | Humour and comments were the most praised part |
| R4 | Different behaviour in each phase (staging, travel, contact, recovery) | ⚠️ | Briefing, travel diversions and endgame are separate; phase awareness is still rough |
| R5 | A hidden, all-knowing GM and an HQ that knows only what HQ could know | ✅ | HQ learns facts only through `release_intel` with a named source |
| R6 | Silence first, short lines | ⚠️ | One short sentence per line; but the general spoke 52 lines in the final game |
| R7 | Jokes, but never false information the players could act on | ⚠️ | Mostly; an invented buyer and wrong markers in the final game |
| R8 | Missions on real terrain, roads, buildings and factions | ✅ | Measured sites, map features, buildings; RHS factions when loaded |
| R9 | No invented places | ✅ | Places come from measured map data and the brain is told to name only real places; invented places ("fish warehouse") were seen before V029 |
| R10 | Curates the game, controls units sensibly, lets players make their own fun | ⚠️ | Commander plays, QRF and diversions work; too easy in the final game |
| R11 | Every action done once and checked before it is reported | ✅ | Truth gate, duplicate guards, honest tasks; three empty orders are the exception |
| R12 | Respects the players' time and choices | ✅ | "Move out" one minute after the briefing; late players teleported in; players choose time and approach |

**6 met, 6 partly met, none missing.**

## 6. Failure catalog: what was fixed

At V020 we catalogued every kind of failure from the logs (13 kinds). Their status in V030:

| # | Failure (V020) | Status in V030 |
|---|---|---|
| F1 | One bad placement failed the whole operation | ✅ fixed: operations laid out by code on measured sites (V028) |
| F2 | Actions and lines done twice | ✅ fixed: duplicate guards (one commander, one arsenal) |
| F3 | Invented geography | ✅ fixed: map features and site database |
| F4 | Chat misread ("ok what's up" taken as approval) | ⚠️ improved: explicit "go" and "move out" |
| F5 | "Done" when nothing was done | ✅ fixed: only the game completes a task (V026) |
| F6 | Too many, badly timed, contradictory messages | ⚠️ improved: budgets, one sentence per line; the general still talked too much |
| F7 | Two sources of truth, stale memory | ⚠️ partly: one brain and one controller; an old story leaked back through memory |
| F8 | Bad pacing (17 min to start, 3 min operation) | ✅ improved: 1 min to "move out", 52-min operation |
| F9 | Wrong faction in some spawns | ✅ fixed: unit check swaps wrong classes |
| F10 | SQF script errors | ⚠️ fewer; still possible on new paths |
| F11 | Transport failures | ⚠️ partly: the QRF truck got stuck |
| F12 | Self-imposed limits shown to players as failures | ✅ fixed |
| F13 | Unreliable vision | ⚠️ still unreliable; used sparingly |

## 7. Limits of this evaluation

We want to be clear about what these numbers can and cannot show:
- **Small sample.** One final game with four players; three ratings. The raters were friends of the team and knew an AI was running the game.
- **No control group.** We didn't run the same operation with a human Zeus for comparison; the human-Zeus videos are a different community and different missions.
- **Our own judgement.** The decision ratings, scorecards and requirements check were done by the team. The V020P review rated only 7 decisions.
- **One map.** Everything was tested on Altis.
- **Logs can miss things.** What players saw on screen is inferred from logs and the feedback video.
- **Models change.** Results depend on the DeepSeek model of November 2026.

## 8. How to repeat the measurements

- **Offline tests** (from `agent\`):
  ```
  python -m unittest discover -s tests -p "test_v0[23]*.py"
  ```
  182 tests, about 20 seconds, all passing. The older suites (`test_v006`–`test_v019`) were written for earlier versions; some of their tests now fail or are skipped because later versions changed that behaviour on purpose.
- **A play session:** the agent writes its console log to `agent/logs/`, a trace of every model call to `zeus_trace.jsonl`, and the operation state to `ops_v030.db`. The dashboard shows tokens and cost live.
- **Player profiles:** `agent/memory/players/` after a session.
- **Human-Zeus videos:** re-run [`tools/youtube_extractor`](../tools/youtube_extractor/).
