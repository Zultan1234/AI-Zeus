# How AI Zeus was developed: timeline, effort and difficulties

This is the short version. Every version, every playtest and every decision is in [PROJECT_HISTORY.md](PROJECT_HISTORY.md); the per-session numbers are in [data/playtests.csv](data/playtests.csv).

## Contents
1. [Effort in numbers](#1-effort-in-numbers)
2. [Timeline](#2-timeline)
3. [The four stages](#3-the-four-stages)
4. [The difficulties we went through](#4-the-difficulties-we-went-through)
5. [How the agent improved](#5-how-the-agent-improved)
6. [Lessons learned](#6-lessons-learned)

---

## 1. Effort in numbers

| | |
|---|---|
| **Calendar time** | **About 6 months.** June to August 2026: early prototypes (`arma-zeus-bot` v1–v6, a companion script that reads the log and sends commands). 27 September to 29 November 2026: the agent in this repo, **9 weeks** of intensive work (V1 to V030) |
| **Versions** | **32 agent versions** (V1–V5, V006–V030, plus V009b and the V020P prototype) and **4 voice-agent versions** |
| **Code at the end** | 22 Python packages (`zeus5`–`zeus30`), 65 SQF files in the mission, a C bridge DLL and a C TeamSpeak plugin |
| **Recorded play sessions** | **33 sessions, about 24 hours** of logged play with the agent running (stage 1: 3.0 h, stage 2: 7.2 h, stage 3: 7.9 h, stage 4: 6.1 h, including the setup video recorded on 5 December) |
| **Model calls in those sessions** | about 2,100 |
| **DeepSeek cost of all logged sessions** | about **$4.70** in total |
| **Offline tests** | grew from 19 (V4) to 588 (V020P); 182 for the final line of versions (V022–V030), all passing |
| **Outside review** | one full architecture review (12–13 November) that led to the V020P prototype and the V021 rebuild |
| **Study material** | 4 recorded human-Zeus operations, about 8 hours of video, mined for behaviour ([HUMAN_ZEUS_VIDEOS.md](HUMAN_ZEUS_VIDEOS.md)) |

Development happened between playtests: a version was built, played the same evening or the next day, and the playtest notes became the next version's to-do list. Most versions took 1–3 days from idea to playtest.

## 2. Timeline

```mermaid
gantt
    title AI Zeus development (2026)
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section Prototypes
    arma-zeus-bot v1-v6                   :2026-06-01, 2026-08-31
    section Stage 1: tools and exploration
    V1 Claude loop, V2 DeepSeek           :2026-09-27, 2026-10-03
    V3 research build, V4 skills          :2026-10-05, 2026-10-06
    V5 human-like Zeus                    :2026-10-06, 2026-10-17
    section Stage 2: basic intelligence, no memory
    V006-V008 task board, registry        :2026-10-18, 2026-10-24
    V009-V011 DLL bridge, skills, attach  :2026-10-24, 2026-11-02
    section Stage 3: memory and state
    V012-V017 eyes, journal, compositions :2026-11-03, 2026-11-08
    V018-V020 operation controller        :2026-11-08, 2026-11-09
    Architecture review                   :2026-11-12, 2026-11-13
    V020P prototype, V021 rebuild         :2026-11-13, 2026-11-16
    V022 one brain + player memory        :2026-11-16, 2026-11-17
    section Stage 4: patching from playtests
    V023-V026 travel, CQB, honest tasks   :2026-11-17, 2026-11-21
    Voice V001-V004                       :2026-11-24, 2026-11-27
    V027 dashboard + voice link           :2026-11-25, 2026-11-27
    V028-V030 leads, briefing, hunt, QRF  :2026-11-27, 2026-11-29
    Final 4-player game                   :milestone, 2026-11-29, 0d
```

| Date | Version | What happened |
|---|---|---|
| Jun–Aug | prototypes | `arma-zeus-bot` v1–v6: a companion script that reads Arma's log and sends commands |
| 27 Sep | V1 | First loop: three agents on Claude, a file bridge, patrols near the player |
| 2–3 Oct | V2 | Same design on DeepSeek: about 10× cheaper |
| 5–6 Oct | V3 → V4 | A careful research pipeline (planner, coder, safe skill language) was too slow; back to direct tool calls |
| 6–17 Oct | V5 | A "human-like" Zeus: Zeus in global chat, HQ on side chat, NPCs you can talk to |
| 18–24 Oct | V006–V008 | Task board, verifier, pacing, mission designer, world registry. Rated **5/10**, then **6/10** |
| 24–28 Oct | V009–V010 | The "alt-tab bug" solved with a DLL bridge; 14 prebuilt skills |
| 29 Oct – 2 Nov | V011 | Location tools, map drawing, attach anything |
| 3–8 Nov | V012–V017 | **Eyes:** sitreps, combat journal, truth gate; 2,461 compositions; the AI camera |
| 8–9 Nov | V018–V020 | The operation controller (SQLite workflow from request to debrief). Every operation failed to build at first |
| 12–16 Nov | review, V020P, V021 | Outside architecture review; a prototype rated 86% good decisions; a strict rebuild that was safe but not fun |
| 16–17 Nov | V022 | **One brain**, an operation file, planned events, an honest HQ, player memory |
| 17–21 Nov | V023–V026 | Map features, travel and diversions, room-by-room buildings, honest tasks |
| 24–27 Nov | Voice V001–V004, V027 | Voices with ElevenLabs, the TeamSpeak bot, the dashboard |
| 27–29 Nov | V028–V030 | Leads, the general's briefing, the hunt, TFAR and ACE, QRF, group-sized operations |
| **29 Nov** | **V030** | **Final game: 4 players, 82 minutes, debrief success, rated 7–9/10** |

## 3. The four stages

| Stage | Versions | Question we were answering | Outcome |
|---|---|---|---|
| **1. Tools and exploration** | V1–V5 | Can a language model run Arma at all, and how fast? | Yes, with direct tool calls on a cheap model; a code-writing approach was too slow |
| **2. Basic intelligence, no memory** | V006–V011 | Can it act like a game master: missions, HQ, NPCs, help on request? | It could do a lot, but it often *said* things that never happened |
| **3. Memory and state** | V012–V022 | Can it know what is really true and remember it? | Eyes, a registry, an operation controller and player memory; one brain instead of many agents |
| **4. Patching from playtests** | V023–V030 | Can a group of friends enjoy a whole evening with it? | Yes, with host nudges: 8.0/10 average in the final game |

## 4. The difficulties we went through

### Technical
1. **Getting commands into Arma.** The first bridge wrote SQF files that the mission polled. Commands only arrived after the host alt-tabbed out of the game. Two versions went into fixing our console before we found the real cause: Arma doesn't notice new files while it has focus. A small DLL that reads the files directly fixed it (V009b–V010).
2. **Seeing the game.** Arma has no API for "what is happening". All state comes back through the game's log file. We built sitreps every 8 s, a combat journal and a heartbeat (V012). Getting a camera picture took a day of failed render-to-texture attempts before a screenshot-crop method worked (V015–V016).
3. **Placing things believably.** Objects clipped into walls, vehicles spawned on roofs, "the docks" ended up in a field. We measured buildings and sites (4,214 places, 147 named features) and made code pick spots by real size.
4. **Attaching objects** (guns on helicopters) needed a ledger, seating by ray casts and repeated camera checks before it looked right (V011, V023–V024).
5. **Live code is fragile.** Our tool-maker let the model write new SQF during play. Its code passed our linter and simulator but broke in Arma, and a broken script can stop the whole mission. We retired it.
6. **Mods.** RHS, ACE and TFAR each change classes and behaviour. A mission saved with mods silently breaks without them (the player spawns on an empty map), so we ship a vanilla mission too.
7. **Voice in TeamSpeak.** Two TeamSpeak clients on one PC share one registry setting; TFAR mutes the bot locally; speech-to-text mixed up languages. Each needed its own workaround.
8. **Token limits.** A hard cut on the size of the AI's view of the game silently dropped the list of active orders in the final game, so three dashboard orders arrived empty. Found in the post-game analysis; not fixed yet.

### AI behaviour
1. **Saying things that never happened.** The most common failure in every stage: "done" when nothing was done, a person in the story who never existed, promises with nothing behind them. Fixed by code checks (the game, not the AI, decides when a task is done), not by prompt rules.
2. **Invented places.** The model named a "fish warehouse" or "the docks" where the map has none. Fixed with the measured map data and a rule to name only real places.
3. **Talking too much.** Up to 2 messages a minute to one player in V020. Line budgets, radio-quiet rules and one short sentence per line.
4. **Too much stuff.** Every version that allowed it placed too many enemies, markers and props. Caps had to be written into code.
5. **Memory cuts both ways.** Without memory Zeus forgot players; with it, old stories came back as "new" operations.
6. **Two brains, one story.** When both the plan and the live model wrote the story, people were invented twice and markers undid "find it yourselves".
7. **Slow operations.** The durable controller took 17 minutes from request to a playable operation in one audit. Later versions plan with code first and use the model only for words.

### Process
1. **The architecture detour.** An outside review was right about the root causes, but the strict rebuild based on it (V021) was safe and no fun: canned replies and no operations. We went back to the tools that worked and kept only the lessons (V022). It cost about a week.
2. **Testing needs real players.** Solo tests missed what four players found in one evening: too easy, a confusing story, voices piling up. Getting a group together was the bottleneck.
3. **Keeping every version.** A new folder for each version, old ones untouched, made radical changes safe to try and easy to undo.

## 5. How the agent improved

| Version | Date | Measured result |
|---|---|---|
| V006 | 19 Oct | rated 5/10 |
| V008 | 24 Oct | rated 6/10 |
| V018 | 9 Nov | every operation failed to build |
| V020 | 9 Nov | 1 of 3 operations completed |
| V020P | 15 Nov | 86% of AI decisions rated good or acceptable, 0 unsafe |
| V025 | 20 Nov | operation "The Grey Case" with 2 players: 22 min, 34 kills |
| V029 | 29 Nov | operation over in about 15 min (too easy) |
| **V030** | **29 Nov** | **52-minute operation, debrief success, average 8.0/10 from 3 players** |

## 6. Lessons learned

1. **Truth before talent.** Eyes and code checks fixed more than prompt rules.
2. **Code owns structure; the model words and reacts.** What code owned worked in the final game; what the model improvised drifted.
3. **Latency beats elegance** in a live game.
4. **Don't fix the wrong layer** (the alt-tab bug).
5. **Less is more, and it has to be enforced.**
6. **Players love the sandbox side**: the comments, the voices and on-demand help got the most praise.
7. **A cheap model is enough** when the structure is in code: about $0.40 an hour for four players.
