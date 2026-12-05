# Features of the final version (Agent V030 + Voice Agent V004)

Every feature below is in the submitted code. Each one is marked:
- ✅ **works**: seen working in a real game;
- ⚠️ **partial**: works, but with known problems (see [EVALUATION.md](EVALUATION.md));
- 🚧 **work in progress**: built and used in play, still being polished.

The version in brackets is the one that added the feature. The full story of each version is in [PROJECT_HISTORY.md](PROJECT_HISTORY.md).

## Contents
1. [Three voices in the game](#1-three-voices-in-the-game)
2. [Operations (missions) built and run by the AI](#2-operations-missions-built-and-run-by-the-ai)
3. [Game-master help on request (sandbox)](#3-game-master-help-on-request-sandbox)
4. [Seeing the game: how the AI knows what is true](#4-seeing-the-game-how-the-ai-knows-what-is-true)
5. [Memory: players, stories and the world](#5-memory-players-stories-and-the-world)
6. [Voice: TeamSpeak, speech-to-text and NPC voices](#6-voice-teamspeak-speech-to-text-and-npc-voices)
7. [Map knowledge](#7-map-knowledge)
8. [Mods](#8-mods)
9. [For the host: dashboard, console and nudges](#9-for-the-host-dashboard-console-and-nudges)
10. [Safety and fairness rules](#10-safety-and-fairness-rules)
11. [Cost control](#11-cost-control)

---

## 1. Three voices in the game

| Who | How players reach it | What it does | Status |
|---|---|---|---|
| **Zeus**, the game master | global chat (text only) | jokes, spawns things, answers requests, runs the game | ✅ (V5) |
| **HQ, "Overlord"** | side chat, or by voice on the TFAR long-range radio | the radio officer: briefings, intel, answers; says **only what HQ could really know** | ✅ (V5, voiced V027) |
| **NPCs** | direct chat, or by speaking within 7–10 m of them | the general, informants, prisoners, locals; each with a name, a persona, what they know and secrets | ✅ (V5, voiced V002) |

- HQ's character is set in the config (Captain Lena Varga, callsign Overlord), and so is the general who briefs in person (General Harlan). See [CUSTOMIZATION.md](CUSTOMIZATION.md).
- Some NPCs are **unreliable**: they may lie, or lead players into an ambush (the "false guide"). ⚠️ (V030)

## 2. Operations (missions) built and run by the AI

Asked for in chat ("make an op for 4 people") or written in `operation.json`.

| Feature | Status |
|---|---|
| **Plan before play:** story, objectives and 4–8 planned events, saved to a plan file so the same plan runs the same way (V022) | ✅ |
| **Sized to the group:** enemy numbers follow the number of players (4 players: 13 in the building, a QRF of 10, 6 on the road home), `difficulty` normal or hard (V030) | ⚠️ |
| **In-person briefing:** the general waits in a barracks room, briefs everyone, takes questions and lets them choose the time (now / dusk / night) and the approach (loud / stealth / undercover); "move out" starts the op (V028–V029) | ✅ |
| **Stealth and undercover:** the enemy spots less at night and in stealth; players in civilian cars or clothes with no weapon showing aren't shot at until they give themselves away (V028) | ⚠️ only "now, loud" was played |
| **Two leads** in different towns: a guarded vehicle to search, or an informant to win over (V028) | ✅ |
| **The hunt:** three possible buildings, with decoys, papers and a getaway car; the target is in the last place the players check (V029) | ✅ |
| **Find it yourselves:** leads are search circles, the final site isn't marked until found (V030) | ⚠️ |
| **A building to clear room by room**, with the target or hostage inside (V025) | ✅ |
| **QRF:** HQ intercepts the enemy calling for help, then trucks arrive (V030) | ⚠️ |
| **The road home:** a reported checkpoint, plus diversions on every journey (ambushes, a herd, a stranded driver, at most one signposted IED) (V024–V030) | ✅ |
| **Honest tasks:** a "talk to" task needs a real conversation, an "arrive" task needs real travel; the game, not the AI, decides when a task is done (V026) | ✅ |
| **Debrief** when every task is really done (V018) | ✅ |
| **A fresh story each time:** the last 6 operations are kept so stories don't repeat (V030) | ⚠️ |
| **Secret people:** a hostage or contact has no task or marker until the players learn about them (V024) | ✅ |
| **No pop-in:** nothing appears where a player can see it (V023) | ✅ |

## 3. Game-master help on request (sandbox)

What players liked most. Examples from real sessions:

| Request | Status |
|---|---|
| Spawn any vehicle or kit by its everyday name ("little bird", "an AN/PRC-152 in the car") | ✅ |
| Put a ready loadout on a player (`give_kit`), place arsenal or ammo boxes | ✅ |
| **Attach anything to anything:** three Mk19s inside a helicopter's doors, then nudged into place by camera checks (V011, V023–V024) | ✅ |
| Swap every vanilla vehicle at base for an RHS one, in the same places and headings | ✅ |
| Teleport a late player to the squad | ✅ |
| Build a manned outpost, a checkpoint across a real road, or a race course | ✅ |
| Change time and weather; set aircraft pylons; heal, revive, turn stamina off | ✅ |
| Fun punishments: push-ups, a lightning bolt next to someone | ✅ |
| Painted vehicles; a kart race course (V013, V026) | ✅ |
| **Shortcuts:** simple requests are done by code in about 1 s, without the language model (V010) | ✅ |

## 4. Seeing the game: how the AI knows what is true

The most common failure in early versions was the AI **saying** things the game never did. The fix was to give it eyes and make code check every claim.

| Feature | Status |
|---|---|
| **Sitreps every 8 s:** where every player is, what they look at, who is near (V012) | ✅ |
| **Combat journal:** who killed whom, with what, at what range (V012) | ✅ |
| **Truth gate:** "done" is only said when the game confirms it; an attachment is reported only when the game says it's attached (V012, V023) | ✅ |
| **World registry (SQLite):** every person, group and vehicle the AI made, with its name and purpose (V008) | ✅ |
| **The AI's own camera:** a small screenshot it checks with a vision model (V016) | ⚠️ |
| **Measured buildings and places:** storeys, rooms, size; real directions with distance and compass (V014, V023) | ✅ |
| **Living towns:** walkers, a market, a café, police, animals and sounds; towns panic in a fight and remember casualties (V013) | ✅ |
| **Map janitor:** at most 8 AI markers on the map (V025) | ✅ |

## 5. Memory: players, stories and the world

| Feature | Status |
|---|---|
| **Player profiles:** one file per player (`agent/memory/players/<name>.json`) with every line exchanged with Zeus and HQ (the last 400), a running summary and short facts. They survive restarts (V021) | ✅ |
| **Profiles from voice:** the voice agent listens to players' TeamSpeak chatter; a small filter keeps at most 2 facts per stretch of talk (likes, habits, running jokes, plans) and adds them to the profile (V027) | ✅ |
| **Zeus uses the profiles** to greet people, keep promises and surprise them later (`remember_player`) | ✅ |
| **Operation memory:** the operation store and record (SQLite), plan files, and the last 6 stories (V018, V030) | ✅ |
| **HQ's knowledge boundary:** HQ learns facts only through `release_intel` with a named source (intercepted radio, locals, patrol reports, drone) (V022) | ✅ |

### How a player profile is built

```
player types in chat ─────────────┐
                                  ├─► lines kept in the player's file (last 400)
Zeus / HQ reply to him ───────────┘        │
                                           ▼  every 20 new lines
                                  fast model writes a ≤100-word summary
                                  + up to 8 short facts ("Only use what is in the lines. Do not invent.")

player talks in TeamSpeak ─► speech-to-text ─► not addressed to HQ or an NPC?
                                           ▼  every ~45 words or 150 s of chatter
                                  small filter keeps ≤ 2 facts worth remembering
                                  ("(from his voice chat) …") ─► same file
```

**A real example** (from the last games, player name hidden). After one evening the agent had written:

> *Summary:* a casual, impatient player who asks Zeus for quick teleports and gear and gets them. He plays the buyer in the negotiation and gets confused by NPC lies. Running joke: he shot the talkative middleman point blank, so HQ keeps reminding him the middleman was "just the middleman". Unfinished: deliver the prisoner to the general.
>
> *Facts from his voice chat:* wishes for random loot encounters on the road; believes the game reacts to what players say out loud; has a strong urge to shoot NPCs who keep talking.

After the last games the agent held profiles for 6 players: 87 facts in all, 46 of them taken from voice chat. The numbers are in [data/player_memory_stats.csv](data/player_memory_stats.csv).

**Privacy:** profiles stay on the host's PC and are git-ignored (`agent/memory/players/`). Voice is transcribed only while a player's microphone is transmitting. Players should know the bot listens.

**The downside, seen in play:** memory cuts both ways. Old notes came back as new questions, and an old story came back as a "new" operation (V030 scorecard).

## 6. Voice: TeamSpeak, speech-to-text and NPC voices

🚧 Work in progress, but used in the final game (687 player utterances heard, 150 lines spoken).

| Feature | Status |
|---|---|
| A TeamSpeak bot (C plugin + Python) that hears players and speaks for HQ and NPCs (Voice V003) | ✅ |
| Speech-to-text only while a player's mic transmits (DeepSeek ASR, about $0.12 per hour of speech) | ✅ |
| "Overlord, …" goes to HQ; speech near a civilian goes to that NPC; Zeus stays text-only | ✅ |
| **NPC voices with ElevenLabs:** one voice per NPC, remembered across sessions (`npc_voices.json`) | ⚠️ one NPC got a female voice |
| HQ on DeepSeek TTS with a radio filter; through TFAR's long-range radio (V029) | ✅ |
| An NPC is heard only by players within 10 m (V004) | ✅ |
| Spoken lines cut to 14 words; the chat keeps the full text | ✅ |
| Median 1.2 s from a player's question to the first audio | ✅ |
| Replies to several players at once can pile up (not batched yet) | ⚠️ future work |

## 7. Map knowledge

- **4,214 measured places on Altis** (checkpoint spots, hilltops, landing zones, hideouts…) in `agent/sites/`.
- **147 named map features** (docks, fuel, churches, military…), so "the docks" are real docks (V023).
- **2,461 hand-made compositions** (checkpoints, camps, outposts) in `agent/zeus14/compositions.json` (V014).
- Place names come from the map; the agent is told never to invent places.

## 8. Mods

| Mod | Status |
|---|---|
| Vanilla Arma 3 | ✅ use the no-RHS mission |
| RHS (USAF, AFRF, GREF, SAF) | ✅ detected automatically; used for factions and vehicles when loaded (`operations.prefer_rhs`) |
| ACE3 | 🚧 a compatibility layer (V029), on only when ACE is loaded: full ACE heals, zip-tied hostages and captives, every AI Zeus action also in the ACE menu, IEDs that ACE can defuse |
| TFAR | ✅ HQ speaks on the long-range radio (V029) |
| LAMBS Danger | 🧪 supported for enemy group behaviour when loaded, but LAMBS was never loaded in our tests |
| Other factions (3CB, CUP, Project OPFOR…) | ⚠️ any loaded faction can be chosen with `set_faction`; only RHS was play-tested |

## 9. For the host: dashboard, console and nudges

- **Web dashboard** at http://127.0.0.1:8765 (V027): map, tasks, plan, players, characters, attachments, token use and cost, and the voice bot's status. The host can type orders there.
- **Console** in the agent window: orders typed there are done literally ("god mode"); `/op plan`, `/op start`, `/note` and more.
- **Notes:** `/note <text>` in the console, or `note:` / `feedback:` in game chat, saves a time-stamped note to `agent/logs/notes_<date>.md` for later review ([PLAYTESTING.md](PLAYTESTING.md)).
- **Nudges:** the agent is not fully autonomous. The host steers it now and then ("send more enemies", "go", "focus on the buyer task").

## 10. Safety and fairness rules

All enforced by code, not only by the prompt:
- Nothing spawns where a player can see it (no pop-in).
- An action is done once and reported only when the game confirms it (no duplicates, no false "done").
- A threat players can't detect (mines, IEDs) must be signposted and announced; at most one IED per operation.
- Caps on enemies, markers, decoration (40 objects) and radio lines; one task at a time.
- AI aim lowered (0.18) so fights are fair.

## 11. Cost control

- One cheap model (`deepseek-flash`) for everything; 87% of input tokens come from the prompt cache.
- About $0.20–0.55 per hour of play (see [EVALUATION.md](EVALUATION.md)).
- Shortcuts skip the model for simple requests; voice is transcribed only while someone is talking.
