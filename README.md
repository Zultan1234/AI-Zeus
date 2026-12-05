# AI Zeus: an AI game master for Arma 3

**Authors:** Amir Darwich · Mahdi Slim  
**Period:** June 2026 (first prototypes) to November 2026 (final version, V030)  
**Course:** EECE 503P (application path). Reviewers can start at **[docs/COURSE_EECE503P.md](docs/COURSE_EECE503P.md)**, which maps each criterion to its evidence.

**▶ Videos:** [setup and demo](https://youtu.be/qmvsIQ-y0CE) · [a full 1-hour operation with 4 players, with Zeus's decisions explained](https://youtu.be/iZ0Zf4zkaY4) · [player feedback](https://youtu.be/lUA-0zEvoHc)

AI Zeus replaces the human “Zeus”, the player who runs an Arma 3 multiplayer session for everyone else. It watches the game, builds complete operations in real places on the map, plays the characters (an HQ radio officer, a general, informants, prisoners), answers players in chat and by voice, and helps on request: vehicles, kits, attachments, teleports. The host no longer has to give up his evening to run the game. He only **nudges** the AI now and then.

![The AI general briefs the squad in person in the barracks](docs/images/briefing.png)

> **Status, honestly:**
> - ✅ **Works:** it generates and runs a **full mission** on its own: briefing, two leads, a hunt, a building to clear, a QRF, a checkpoint on the road home, debrief. It also works as an on-demand sandbox Zeus (vehicles, kits, attachments, compositions).
> - ⚠️ **Needs nudges:** it is **not fully autonomous**. The host still has to nudge it now and then to keep it on track (“send more enemies”, “go”, “focus on the buyer task”). When the language model improvises the story, it can drift.
> - 🚧 **Work in progress:** the **voice agent** (TeamSpeak bot) and **ACE compatibility** work in play, but are still being polished.

**Installation:** see **[INSTALL.md](INSTALL.md)** or the [setup video](https://youtu.be/qmvsIQ-y0CE). It runs on vanilla Arma 3, no mods needed.

**Try it, and help us improve it:** anyone can run AI Zeus with their own group. If you do, please send us your logs and feedback; see **[docs/PLAYTESTING.md](docs/PLAYTESTING.md)**. Every version so far was built from what real playtests showed.

**Documentation:**

| Document | What's in it |
|---|---|
| [docs/COURSE_EECE503P.md](docs/COURSE_EECE503P.md) | **For the course:** each criterion with its evidence, failure matrix, security and human control |
| [docs/EVALUATION.md](docs/EVALUATION.md) | **How we evaluated it** (method, results, requirements check, failure catalog, limits) |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | **Timeline**, effort in numbers, the difficulties we went through, lessons |
| [docs/FEATURES.md](docs/FEATURES.md) | **Every feature**, marked works / partial / work in progress, incl. player profiles built from chat and voice |
| [docs/TOOLS.md](docs/TOOLS.md) | **All 123 tools** the AI can use, generated from the code |
| [docs/CUSTOMIZATION.md](docs/CUSTOMIZATION.md) | Choosing the mission and operation, changing the Zeus/HQ/general personas, writing missions with a bigger model |
| [docs/DESIGN.md](docs/DESIGN.md) | Who decides what, the design rules, the safety design, how versions were made and tested, what was designed but not built, a glossary |
| [docs/HUMAN_ZEUS_VIDEOS.md](docs/HUMAN_ZEUS_VIDEOS.md) | What we learned from recordings of human game masters (data in [docs/data/human_zeus_videos/](docs/data/human_zeus_videos/)) |
| [docs/PLAYTESTING.md](docs/PLAYTESTING.md) | How to run a session and send us your logs and feedback |
| [docs/DEVELOPER_NOTES.md](docs/DEVELOPER_NOTES.md) | For developers: the code layers, every package and mission file, console commands, adding a tool, Arma pitfalls |
| [docs/PROJECT_HISTORY.md](docs/PROJECT_HISTORY.md) | The full history: every version, playtest and decision |
| [docs/data/](docs/data/) | The data behind the numbers (CSV), and the human-Zeus video extraction |

---

## Contents
1. [Results](#1-results)
2. [Videos](#2-videos)
3. [What it does](#3-what-it-does)
4. [How it works](#4-how-it-works)
5. [How it was built and tested](#5-how-it-was-built-and-tested)
6. [Limitations and future work](#6-limitations-and-future-work)
7. [Repository layout](#7-repository-layout)
8. [API keys and security](#8-api-keys-and-security)
9. [Credits](#9-credits)

---

## 1. Results

How each number was measured is explained in [docs/EVALUATION.md](docs/EVALUATION.md); the raw values are in [docs/data/](docs/data/).

### Final evaluation: 29 November 2026, 4 players, 82 minutes
Agent V030 + mission `AI_ZEUS_TEST_ALTIS_V030` with RHS, ACE and TFAR, plus Voice Agent V004 in TeamSpeak.

| Measure | Result |
|---|---|
| Operation | “The Second Man in the Van”: briefing at 21:01, *move out* at 21:02, **debrief: success** at 21:54 (**52 min**) |
| Stability | No crash; the decision loop worked for the whole session |
| Player ratings | **8–9/10**, **7/10**, **8.5/10**: an average of about **8.0/10** |
| Combat | 35 enemies killed, 0 players killed by the enemy (too easy, see limitations) |
| Cost | **$0.24** on the DeepSeek bill for the hour of the mission |
| Tokens | about **6.5 M input tokens per hour, 87% served from the prompt cache**, and about 100 k output tokens per hour, in about 150 model calls |
| Speed | median model decision 4.4 s (90th percentile 21 s); voice: **1.2 s** median to first audio |
| Voice | 687 player utterances heard, 150 lines spoken (108 ElevenLabs NPC lines, 39 HQ radio lines) |

### What the players said

| Player | Rating | Feedback (paraphrased from the recording) |
|---|---|---|
| Player from Romania | 8–9 / 10 | Good, but needs a little polish because some things are glitched. Really cool, especially the comments. |
| Player from Kuwait | 7 / 10 | Pretty good and very convenient: when he joined, it teleported him straight to the squad. **Awareness of what is happening in the game is the main thing holding it back**; fixing that would improve it a lot. Impressive. |
| Second player from Romania | 8.5 / 10 | Funny, needs polish, but nice and fun. |

### Scorecard of the final version’s own goals (checked against the logs)

| V030 goal | Result |
|---|---|
| Enemies sized for the group (4 players: 13 in the building / QRF of 10 / 6 on the road home) | ⚠️ Planned correctly; the building held 7 (one floor); QRF partly arrived; road-home checkpoint ✅ |
| A new story every time | ❌ The previous game’s story leaked back through the chat brain’s memory |
| Players find the target themselves (search circles, “Target” only on arrival) | ⚠️ The code did it; the live model’s own markers undid it |
| QRF warning, then trucks | ⚠️ Warning ✅; trucks came from the players’ side and one got stuck |
| Checkpoint on the road home, announced | ✅ |
| At most one IED, signposted and announced | ⚠️ Signposted, not announced |
| No duplicate arsenal or commander | ✅ |

**3 passed · 5 partial · 1 failed · 2 not triggered** (the false guide and the road-fight share didn’t come up).

### Improvement over time

| Version | Date | Measured result |
|---|---|---|
| V006 | 19 Oct | rated **5/10** |
| V008 | 24 Oct | rated **6/10** |
| V018 | 9 Nov | every operation failed to build |
| V020 | 9 Nov | 1 of 3 operations completed |
| V020P (prototype) | 15 Nov | **86%** of AI decisions rated good or acceptable, 0 unsafe |
| V029 | 29 Nov | operation over in about 15 min (too easy, target marked at once) |
| **V030** | **29 Nov** | **52-minute operation, debrief success, average 8.0/10 from 3 players** |

---

## 2. Videos

- **Setup and demo:** https://youtu.be/qmvsIQ-y0CE (how to install and start everything, and a demo of tasks)
- **A full operation, explained:** https://youtu.be/iZ0Zf4zkaY4 (a 1-hour operation with 4 players, condensed, with each decision by the AI Zeus explained)
- **Player feedback on the final version:** https://youtu.be/lUA-0zEvoHc
- **Recordings of human Zeus sessions we studied** (public videos by other Arma units, used only as reference material for how a good human Zeus paces a game):
  - https://www.youtube.com/watch?v=RX1i4nq9iBc
  - https://youtube.com/live/sg9w7ALOfBY
  - https://www.youtube.com/live/NA17e8PYESU
  - https://www.youtube.com/watch?v=flBGJ71Ac9U
  - (also tried: https://www.youtube.com/watch?v=oRnA7DAk3Fg and https://www.youtube.com/watch?v=68SX9FHD_8o, which had no usable captions)
- What we extracted from them: [docs/data/human_zeus_videos/](docs/data/human_zeus_videos/) (868 events from 7.9 hours of footage).

---

## 3. What it does

Players talk to three kinds of voice:

| Who | Channel | Role |
|---|---|---|
| **Zeus** | global chat (text only) | the game master: jokes, spawns vehicles and kits, attaches weapons, teleports late players |
| **HQ “Overlord”** | side chat or the TFAR long-range radio (voiced) | the radio officer; says **only what HQ could really know** (intercepts, patrol reports, locals) |
| **NPCs** | direct chat or speaking near them (voiced, heard only within 10 m) | the general who briefs you, informants, prisoners, locals, some of them unreliable |

**An operation** (asked for in chat, e.g. “make an op for 4 people”):
1. The plan is sized to the group; the host says **“go”**.
2. **General Harlan** waits in a barracks room at HQ, briefs everyone in person, takes questions and choices (now / dusk / night, loud / stealth / undercover). **“Move out”** starts the op.
3. **Two leads** in different towns: a guarded vehicle to search, or an informant to win over.
4. **The hunt:** three possible buildings in a town, with decoys, papers and a getaway car.
5. **A building to clear** room by room, with the target or hostage inside.
6. **A QRF:** HQ intercepts the enemy calling for help; trucks arrive.
7. **The road home:** a reported checkpoint, plus diversions on every journey (ambushes, a herd, a stranded driver, at most one signposted IED).
8. **Debrief** when the game, not the AI, says every task is done.

**It remembers players.** Every player gets a profile: what he asked for, what was promised, running jokes, and facts the voice agent picked up from his TeamSpeak chatter ("wants no stamina", "always needs to leave early"). Zeus uses it to greet people and surprise them later. See [docs/FEATURES.md](docs/FEATURES.md#5-memory-players-stories-and-the-world).

**It can be customized.** Pick the mission (RHS or vanilla) and the operation for each session, write your own story in `operation.json` (or have a bigger model write it), and change the personalities of Zeus, HQ and the general. See [docs/CUSTOMIZATION.md](docs/CUSTOMIZATION.md).

**On request, any time** (examples from real sessions): spawn kits or vehicles, swap every vanilla vehicle at base for an RHS one, attach three Mk19s inside a helicopter’s doors, build a manned outpost.

| First try | After “bring them inside the doors” |
|---|---|
| ![Mk19s mounted around the outside](docs/images/mk19_first_try.png) | ![Mk19 seated in the gunner door](docs/images/mk19_inside_doors.jpg) |

| Outpost, guards on the tower and container roofs | Checkpoint across a real road |
|---|---|
| ![Outpost composition](docs/images/outpost.png) | ![Checkpoint](docs/images/checkpoint.jpg) |

---

## 4. How it works

### 4.1 System flowchart
Yellow nodes use an AI model; everything else is plain code. The dotted arrows go back up the chain.

```mermaid
flowchart LR
  subgraph IN[Inputs]
    A1[Player chat]; A2[Player voice]; A3[Game events]; A4[Operator nudges]
  end
  subgraph INTAKE[Intake]
    B1[Speech-to-text]:::llm; B2[Log reader & sitreps]; B3[Chat batching]; B4[Event queue]
  end
  subgraph DECIDE[Decide]
    C1[One brain]:::llm; C2[Operation designer]:::llm; C3[Operation controller]; C4[Code shortcuts]
  end
  subgraph ACT[Check & act]
    D1[Guards & truth gate]; D2[Tools - 109]; D3[Camera check]:::llm; D4[DLL bridge]
  end
  subgraph OUT[Output]
    E1[Arma mission]; E2[Zeus / HQ / NPC lines]:::llm; E3[Voices - TTS]:::llm; E4[Dashboard]
  end
  IN --> INTAKE --> DECIDE --> ACT --> OUT
  D1 -. refused / result: rethink .-> C1
  C3 -. next phase: events .-> B4
  E1 -. game confirms: new events .-> B2
  MEM[(Memory & storage: world registry, operations DB, player memory, traces)]
  DECIDE <--> MEM
  classDef llm fill:#FFE7A8,stroke:#C98A00,color:#3A2A00;
```

### 4.2 The parts

| Part | What it is |
|---|---|
| **Arma 3 mission** (`mission/`, SQF) | Reports everything to Arma’s log, runs NPC “puppets” (follow, lead, board), enemy plays (ambush, flank, hunt), the hunt, the QRF, close-quarters fills, plus the ACE and TFAR layers |
| **Bridge** | A small custom DLL (`agent/extension/aizeus_x64.dll`, source in `agent/mod_src/`) that the mission calls every 0.2 s to fetch commands; the agent installs it into the Arma folder |
| **Senses** | Tail the `.rpt` log live: chat, kills, deaths, objectives, TFAR key presses; a **sitrep every 8 s** per player (position, building, vehicle seat, view, health, activity); on-demand queries; cached map knowledge (4,214 measured places, 147 named features, 2,461 compositions); an AI camera (a picture-in-picture view screenshotted and judged by a vision model) |
| **One brain** | One queue for chat, voice, operator orders, planned events and game events. One model call per item, in a **tool-use loop** (up to 5 rounds) over about **109 tools**. Deep “thinking” is used only for the director role; chat runs in fast mode |
| **Prompting** | A **fixed, cached prefix** (persona, rules, tool list) plus a **live part** (sitrep, memory, what HQ knows, the operation plan), capped at about 7,000 characters. The stable prefix is why 87% of input tokens come from the cache |
| **Operation controller** | Runs each operation as a **graph of states** in SQLite: leads branch → merge at the hunt → building → QRF → road home → debrief. Jobs have idempotency keys. **Only verified game events move it forward**, never the model’s word |
| **Guards** | Code refuses false or harmful actions with a reason the model can act on: HQ can’t state what it couldn’t know; NPCs can’t claim actions they can’t do; nothing appears where a player can see it; no duplicate story items; only the game completes a task |
| **Memory and storage** | World registry (SQLite: every squad, vehicle, character), operations DB, per-player memory files (every line exchanged plus a running summary), operation and plan files the host can edit, traces of every model call |
| **Dashboard** | http://127.0.0.1:8765: live map, tasks, people, objects, tokens and cost, and a command box for the host’s nudges |
| **Voice agent** (`voice_agent/`) | A second TeamSpeak client with a custom C plugin: transcribes each player only while his mic transmits, routes the text (Overlord → HQ, near an NPC → that NPC), speaks HQ (DeepSeek TTS with a radio filter) and NPCs (ElevenLabs, one voice per NPC, whispered only to players within 10 m) |

![Dashboard](docs/images/dashboard.png)

### 4.3 Models
- **DeepSeek `deepseek-flash`** for every text role (brain, HQ, NPCs, designer), plus DeepSeek speech-to-text and HQ text-to-speech.
- **ElevenLabs Flash v2.5** for NPC voices.
- Claude was used in V1. We moved to DeepSeek because it was about 10× cheaper per call.

### 4.4 Tools, and a tool-maker that failed
V030 has **123 tools**, 114 of them for the main brain (the full list is in [docs/TOOLS.md](docs/TOOLS.md)). Examples by kind:

| Kind | Examples |
|---|---|
| Create | `spawn_units`, `spawn_vehicle`, `build_scene`, `qrf`, `convoy` |
| Change | `attach_object`, `replace_vehicle`, `give_kit`, `teleport`, `smite` |
| Direct people | `puppet`, `group_play`, `civilian_order` |
| Speak | `gm_say` (Zeus), `radio` (HQ), `npc_say`, `release_intel` |
| Know | `lookup`, `sitrep`, `area_map`, `sites`, `directions`, `look` |
| Operations | `design_operation`, `set_objective`, `mark`, `op_approach` |

There are also 14 prebuilt skills (road ambush, IED, minefield, mortar team…) and code shortcuts for simple requests (about 1 s, no model call).

**The tool-maker that failed (V3–V020).** A coder model wrote new skills in a safe mini-language, which a linter and a simulator checked before they ran in the game. It was retired for two reasons:
- The light model’s code passed our checks but broke inside Arma, the only real SQF runtime.
- Testing new code during a live mission can stop the mission’s scripts from running.

---

## 5. How it was built and tested

**About 6 months; 32 agent versions (V1–V030, plus V009b and the V020P prototype) in four stages.** Every version was a new folder, so we could always roll back.

| Stage | Dates | Versions | Focus |
|---|---|---|---|
| Prototypes | Jun–Aug 2026 | `arma-zeus-bot` v1–v6 | A companion script that reads the log and sends commands |
| 1. Tools and exploration | 27 Sep–17 Oct | V1–V5 | Claude → DeepSeek; three agent designs; the file bridge |
| 2. Basic intelligence, no memory | 18 Oct–2 Nov | V006–V011 | Task checks, HQ persona, mission designer, DLL bridge |
| 3. Memory and state | 3–17 Nov | V012–V022 | Sitreps, combat journal, operation database, player memory; two architecture rebuilds |
| 4. Final versions | 17–29 Nov | V023–V030 | Fixes from each playtest; dashboard, voice, briefings, the hunt, ACE/TFAR |

**Testing:**
- About **24 hours** of logged in-game sessions across 33 recorded sessions, with 7 different players (solo, duo, and a 4-player final). Per-session data: [docs/data/playtests.csv](docs/data/playtests.csv).
- After every session: read the agent log (about 100 lines a minute), the Arma log and the voice transcript; write an analysis with root causes; fix it in a new version; add regression tests. The offline suite grew from 19 to 588 tests, including a fake game that runs whole operations.

**Data used to improve the prompts and behaviour:**
- traces of every model call;
- host markers typed during play (`/good`, `/bad`, `/boring`, `/fun`);
- the owner’s ratings of AI decisions;
- player feedback;
- the human Zeus recordings above, mined with [`tools/youtube_extractor`](tools/youtube_extractor/) (captions → DeepSeek event extraction → statistics and summaries, about $0.45 for 4 videos).

**Five turns that shaped the design:**
1. A careful planner → coder pipeline was too slow for a live game.
2. A two-version bug turned out to be Arma’s file cache; the DLL fixed it.
3. Most false statements came from not seeing the game, so we gave the agent “eyes” (sitreps every 8 s and a combat journal).
4. A strict, safety-first rebuild (V021) was correct but no fun; its lessons were merged back into one brain (V022).
5. Every time the model owned story structure it drifted, so code took over the structure piece by piece.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the timeline and the difficulties, [docs/EVALUATION.md](docs/EVALUATION.md) for the evaluation method, and [docs/PROJECT_HISTORY.md](docs/PROJECT_HISTORY.md) for every version, playtest, cost and decision.

---

## 6. Limitations and future work

**Limitations of V030:**
- **Needs nudges:** the host has to step in occasionally to keep the operation on track.
- **Awareness:** the agent doesn’t always understand what each player is doing at that moment. This was the main player complaint.
- **Story drift:** when the plan lacks a key person, the model invents one; old stories can leak back from memory; the live model can give away the target with markers.
- **Too easy:** enemy accuracy is 0.18, and nobody died in the final game.
- **Operations can feel stale and repetitive:** they need more choices, twists and people who react.
- **Voice (work in progress):** NPC replies queue up when several players talk at once (voice is not batched the way chat is); speech recognition sometimes picks the wrong language.
- **ACE (work in progress):** medical, captives, interactions, IEDs and the arsenal are wired in, but not every ACE event has been tested in play.
- **Mods:** two missions are included: `AI_ZEUS_TEST_ALTIS_V030` (with RHS, ACE and TFAR) and `AI_ZEUS_TEST_ALTIS_NORHS_V030` (vanilla Arma 3, no mods needed). The same agent runs both; it detects which mods are loaded.

**Future work:** “polish” is most of what remains, and it needs data from many live playtests:
- better situational awareness;
- code owns every story fact, and the model only words and reacts;
- voice batching like chat;
- harder and more varied operations;
- a replay test harness built from real logs;
- sharing it with more groups.


The full list, in priority order, is in [docs/DESIGN.md, section 6](docs/DESIGN.md#6-what-the-next-version-should-do), along with what was designed but never built (section 5). Playtests from more groups would help most: see [docs/PLAYTESTING.md](docs/PLAYTESTING.md).
---

## 7. Repository layout

```
.
├── README.md                 this file
├── INSTALL.md                installation and setup (Arma, keys, TeamSpeak)
├── keys.example.bat          copy to keys.local.bat and add your API keys (git-ignored)
├── agent/                    the final agent, V030 (Python; layered on V020-V029)
│   ├── zeus_v030.py          entry point (start_v030.bat)
│   ├── zeus5 ... zeus30/     version packages (runtime, tools, controller, brain, V030 rules)
│   ├── config.json           settings (set mission_dir here)
│   ├── extension/, mod_src/  the Arma DLL bridge and its C source
│   ├── sites/                cached map knowledge for Altis
│   └── tests/                offline tests (182 pass: python -m unittest discover -s tests -p "test_v0[23]*.py")
├── mission/AI_ZEUS_TEST_ALTIS_V030.Altis/         the Arma 3 mission, RHS version (SQF)
├── mission/AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis/   the same mission for vanilla Arma 3 (no mods)
├── voice_agent/              Voice Agent V004 (TeamSpeak bot + plugin source) - work in progress
├── tools/youtube_extractor/  Colab notebook that mines human-Zeus videos for tuning data
├── tools/collect_playtest_logs.bat   zips your last session's logs to send us (see docs/PLAYTESTING.md)
├── .github/ISSUE_TEMPLATE/   playtest report and bug report forms
└── docs/
    ├── COURSE_EECE503P.md    course criteria mapped to evidence
    ├── EVALUATION.md         how it was evaluated, and the results
    ├── DESIGN.md             design rules, safety design, process, backlog, glossary
    ├── PLAYTESTING.md        how to playtest and send us logs
    ├── DEVELOPER_NOTES.md    code map, console commands, SQF pitfalls
    ├── DEVELOPMENT.md        timeline, effort, difficulties, lessons
    ├── FEATURES.md           every feature and its status
    ├── TOOLS.md              all 123 tools
    ├── CUSTOMIZATION.md      missions, operations, personas, bigger-model missions
    ├── HUMAN_ZEUS_VIDEOS.md  what we learned from human game masters
    ├── PROJECT_HISTORY.md    every version, playtest and decision
    ├── data/                 CSV data behind the numbers; human_zeus_videos/ extraction
    ├── PLAYTEST_V030.md      the final playtest report
    ├── NOTE_FOR_AI_ASSISTANTS.md   notes for an AI helping you (incl. no-RHS version)
    ├── version_notes/        design notes for V022-V030
    └── images/               screenshots
```

---

## 8. API keys and security
- **No API keys are stored in this repository.** All keys go in one local file, `keys.local.bat`, which is listed in `.gitignore`. Copy `keys.example.bat` to make it; see [INSTALL.md](INSTALL.md).
- Both start scripts (`agent/start_v030.bat` and `voice_agent/start_voice_v004.bat`) load that file, so the keys reach the programs as environment variables. You can also set `DEEPSEEK_API_KEY` and `ELEVENLABS_API_KEY` as Windows environment variables instead.
- Never commit `keys.local.bat`, `KEY.txt` or anything under `agent/logs/` or `agent/memory/players/`, which hold chat transcripts.

---

## 9. Credits
- **Amir Darwich** and **Mahdi Slim**: design, development and testing.
- **Playtesters:** amsid, AMIR, Phantom, ranee, SnowFox, Face. New playtesters are welcome: see [docs/PLAYTESTING.md](docs/PLAYTESTING.md).
- **Built with:** Arma 3 (Bohemia Interactive); the RHS, ACE3, CBA_A3 and Task Force Arrowhead Radio mods; DeepSeek (text, images, speech recognition, HQ voice); ElevenLabs Flash v2.5 (NPC voices); TeamSpeak 3. Much of the code and documentation was written with the help of Claude (Anthropic), and the architecture was reviewed by Claude Fable.
- **Compositions:** the 2,461 scenes in `agent/zeus14/compositions.json` were converted from ZEC "Zeus and Eden Templates" (2600K and contributors) and ALiVE compositions, which are licensed under the **GPL-2**.
- **Reference videos:** the human Zeus sessions linked above belong to their creators and were used only for analysis.

<!-- Choose and add a LICENSE file before publishing. -->
