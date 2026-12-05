# Customizing AI Zeus

AI Zeus is meant to be shaped by the host. Nothing below needs code changes: you edit two text files (`agent/operation.json` and `agent/config.json`), or simply ask in game.

## Contents
1. [Pick the mission (map setup) for the session](#1-pick-the-mission-map-setup-for-the-session)
2. [Pick the operation: ask in game, or write it yourself](#2-pick-the-operation-ask-in-game-or-write-it-yourself)
3. [Change the personalities](#3-change-the-personalities)
4. [Tune the operations](#4-tune-the-operations)
5. [Write a mission with a bigger model](#5-write-a-mission-with-a-bigger-model)
6. [Other settings worth knowing](#6-other-settings-worth-knowing)

---

## 1. Pick the mission (map setup) for the session

Two Arma missions ship with the repo; the same agent runs both:

| Mission | Use it when |
|---|---|
| `mission/AI_ZEUS_TEST_ALTIS_V030.Altis` | everyone has RHS (ACE and TFAR are used when loaded) |
| `mission/AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis` | vanilla Arma 3, no mods |

Set `mission_dir` in `agent/config.json` to the one you host. The agent detects the loaded mods by itself (RHS factions, ACE, TFAR, LAMBS). To prefer vanilla units even with RHS loaded, set `operations.prefer_rhs` to `false`.

## 2. Pick the operation: ask in game, or write it yourself

Every session can be a different operation.

**A. Ask in game** (easiest). In global chat: *"zeus, make an op for 4 people, a hostage rescue at night"*. The agent drafts a plan sized to the group, shows the idea, and the host says **"go"**. The general then briefs everyone at HQ.

**B. Write it yourself** in `agent/operation.json`, then type in the agent console:
```
/op plan      makes the plan from operation.json (story, objectives, 4–8 planned events)
/op events    shows the planned events
/op start     runs it
```
The plan is saved to `agent/operations/<name>.plan.json` with a readable `.plan.md` copy. The same plan runs the same way every time, so you can replay a good one.

| Field in `operation.json` | What it does |
|---|---|
| `name` | the operation's name |
| `briefing` | what HQ tells the players, and all HQ knows at the start |
| `zeus_only` | **secret story notes** only Zeus knows: twists, who lies, where things really are. HQ never sees them |
| `zeus_behavior` | how Zeus should behave in this operation (tone, how much to help) |
| `players` | how many players to plan for |
| `difficulty` | free words, read by the planner: e.g. `easy`, `normal`, `hard` |
| `twists` | how many surprises: `low` (about 5 planned events, gentle), `normal` (6) or `high` (7–8, sharper twists) |
| `hq_intel_sources` | how HQ may learn things: `intercepted radio`, `locals`, `patrol reports`, `drone` |

`operation.json` in the repo holds an example, "Operation Night Ferry". The agent never writes into this file during play; runtime changes to the briefing stay in memory.

## 3. Change the personalities

All in `agent/config.json`:

| Setting | Default | What it changes |
|---|---|---|
| `persona` | a fun, laid-back gamer friend who teases but is on the players' side | **Zeus's personality**: write any character you like (strict drill sergeant, sarcastic narrator…) |
| `hq_persona.name`, `.callsign`, `.personality` | Captain Lena Varga, "Overlord", calm, warm and dry-humoured | the radio officer |
| `hq_tone` | short, professional radio voice, no humour on the net | how HQ sounds on the radio |
| `v028.general_name` | General Harlan | the officer who briefs in person |
| `v029.commander.persona` | an older army general, calm, firm, few words, dry humour | the general's personality |
| `gm_max_words`, `radio_max_words` | short | how long Zeus's and HQ's lines may be |
| `zeus_behavior` (in `operation.json`) | | a per-operation note on behaviour, on top of the persona |

NPC voices are chosen per character and remembered in `voice_agent/npc_voices.json`; edit that file to give an NPC a different ElevenLabs voice.

## 4. Tune the operations

`agent/config.json → v030`:

| Setting | Default | Meaning |
|---|---|---|
| `players_default` | 4 | plan enemy numbers for this many players when the request doesn't say |
| `difficulty` | normal | `hard` is about 1.4× the enemies |
| `qrf`, `qrf_delay_s` | on, 45 s | a quick reaction force after the final fight starts, with a warning from HQ first |
| `wave_home` | on | a manned checkpoint on the road home |
| `search`, `search_circle_m` | on, 350 m | leads shown as search circles; the final site is not marked until found |
| `fight_share` | 0.5 | share of road diversions that are fights |
| `mines_per_op` | 1 | at most this many IEDs, always signposted and announced |
| `false_guide_chance` | 0.5 | chance an operation gets a local who leads players into an ambush |
| `unreliable_locals` | 0.3 | share of locals who lie |
| `fresh_story`, `recent_ops` | on, 6 | don't repeat the stories of the last 6 operations |

`v029.shell_game` sets up the hunt (how many possible buildings, how far apart). `v028` sets how far from HQ operations may go.

## 5. Write a mission with a bigger model

The agent runs on a small, cheap model for speed. For a **hand-crafted** operation, you can have a larger model (Claude, GPT and the like) write the `operation.json` instead, with real data to work from:

1. **Gather the material:**
   - what makes a good session: [HUMAN_ZEUS_VIDEOS.md](HUMAN_ZEUS_VIDEOS.md), and the extracted data in [data/human_zeus_videos/](data/human_zeus_videos/) (`ALL_VIDEOS_SUMMARY.md` first; then each video's `summary.md` and, for detail, `events.jsonl`);
   - real places on the map: `agent/sites/map_features_altis.json` (147 named features: docks, churches, fuel…) and `agent/sites/sites_altis.json` (4,214 measured places);
   - the `operation.json` example and the field table in section 2.
2. **Ask the big model** for one `operation.json` with a short `briefing`, a rich `zeus_only` (people, who lies, where things really are, two or three twists), and the number of players. Tell it to use only towns and features from the map files.
3. Save it as `agent/operation.json`, run `/op plan`, and read `operations/<name>.plan.md`. Edit and re-plan if needed.
4. `/op start` when the players are ready.

The small model still runs the game live; the big model only writes the story, once, before play. This costs a few cents and gives better stories than asking in chat.

## 6. Other settings worth knowing

| Setting | What it does |
|---|---|
| `admins` | players whose chat orders to Zeus are done literally, like console orders |
| `models` | which model each role uses (all `deepseek-flash` by default) |
| `features` | switch whole parts on or off (mission designer, persona, map drawing…) |
| `tactics.difficulty`, `commander.difficulty` | how clever enemy groups are |
| `v027.dashboard_port`, `v027.open_browser` | the web dashboard |
| `v027.ts_names` | TeamSpeak nickname → in-game name, when they differ |
| `v029.tfar` | HQ on the TFAR long-range radio: `auto`, `on` or `off`, and the frequencies |

Every section of `config.json` has a `_help` line explaining its settings.
