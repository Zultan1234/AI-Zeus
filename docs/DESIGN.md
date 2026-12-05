# Design: rules, safety, process, and what was designed but not built

This document collects what cuts across versions. [PROJECT_HISTORY.md](PROJECT_HISTORY.md) tells the story version by version; [FEATURES.md](FEATURES.md) lists what the final version does.

## Contents
1. [Who decides what](#1-who-decides-what)
2. [Rules the project settled on](#2-rules-the-project-settled-on)
3. [The safety design](#3-the-safety-design)
4. [How versions were made and checked](#4-how-versions-were-made-and-checked)
5. [Designed but never built](#5-designed-but-never-built)
6. [What the next version should do](#6-what-the-next-version-should-do)
7. [Glossary](#7-glossary)

---

## 1. Who decides what

The central lesson of the project: **code owns structure; the model words and reacts; the human keeps authority.**

| Who | Decides | Examples |
|---|---|---|
| **The model** (one brain, DeepSeek) | What to say, how to react, what a player's free-form request means | Zeus's replies, HQ on the radio, NPC dialogue, picking tools for "give me a civilian car" |
| **Deterministic code** | Everything structural | Operation layout on measured map sites, the enemy budget, when a task is done, diversions, the QRF, the checkpoint on the road home, the 10 m NPC hearing range |
| **The human** (host) | Authority | Approving an operation ("go"), console and dashboard orders, admin orders in chat |

**Why not rules alone:** players say anything ("take me to Mahdi", "grab that weapon"). Understanding free speech and playing a character needs a model.

**Why not the model alone:** every time the model owned structure, it drifted. It invented people, put an objective 500 m out to sea, and marked tasks done early.

**Simpler designs we tried and rejected:**
- three agents on timers (V1);
- a planner → specifier → matcher → coder pipeline (V3), rejected because it was too slow;
- a strict gated kernel (V021), rejected because it was safe but no fun.

---

## 2. Rules the project settled on

### From the owner (binding by the end)
1. **Less is more.** Most moments are HOLD. Never disturb fighting, recovery, or players having fun.
2. **Reads are based on facts.** Say why a player does something only if he said so, or if it's the only reasonable explanation. A guess must be called a guess. This came from the "waiting for transport" mistake in the V020P review.
3. **HQ intel depends on the players.** No drone reports while a player flies his own drone. A realistic op gets less help, a small group more.
4. **Requests are not black or white.** A convenience request gets a short no, with no unasked alternatives. A real need, such as a destroyed vehicle, may get believable help ("search the town", with a car placed there out of sight).
5. **Group posture can be controlled; unit skill can't.** Behaviour, combat mode, speed, formation and stance are fine to change. Skill is not, because it changes difficulty invisibly.
6. **Build for groups, not one player.** Spread the op out, give choices, confirm everything exists, and don't tune for one op.

### Hard safety rules (kept in every design after the architecture review)
1. No duplicate world actions.
2. A timeout alone is never a failure: the state stays "unknown".
3. No success is claimed before the game confirms it.
4. HQ never learns hidden information.
5. Never two controllers on one mission.
6. Never report a loop as off without evidence.
7. Never claim an Arma feature works before it has been seen in Arma.
8. An API key is never displayed, logged or copied outside its start file.

### From the human-Zeus videos ([HUMAN_ZEUS_VIDEOS.md](HUMAN_ZEUS_VIDEOS.md))
1. Signpost anything that can kill before it is seen.
2. One sourced warning per fight when an unseen group closes in, and never late.
3. Nothing new appears on ground cleared in the last 15 minutes.
4. A player who asks "what now?" always gets guidance.
5. A short "negative" is fine; with a real need, offer one real alternative.
6. Busy players are left alone.
7. Never create anything in view.
8. Promise only what exists.
9. The endgame is where HQ talks most.

---

## 3. The safety design

These mechanisms were built for the V020P prototype and V021, the safety-first versions. V022 kept their rules but went back to the simpler tool path.

### Action states
Every world change is written to disk before it is sent, then moves on only with evidence:

```
recorded → sent → accepted → reported → committed      (confirmed by a probe)
                         ↘ unknown (stays until there is evidence)
              → not_executed | failed (after a sweep) | void (the mission restarted)
```

- The same action id may be re-sent at any time; the mission refuses duplicates.
- A **new** id for the same purpose is allowed only after the old one is `not_executed`, `failed` or `void`, and never while it is `unknown`.

| Action shape | Examples | What is tracked |
|---|---|---|
| Instant | marker, stance | the command only |
| Bounded | spawn, place a scene | one result and one probe |
| Run | transport, patrol, an enemy play | delivery, acceptance, progress by stage, outcome |

### The admission contract
An old (V020) function became usable in V021 only when six things were written down for it:
1. the fixed command that calls it;
2. how its products are identified;
3. the probe that verifies it;
4. how it is undone;
5. what players can see from it;
6. its retry class.

Anything without all six stayed in quarantine. V021 admitted 13 V020 tools this way.

### Acting levels and the self-test
Each level was licensed per mission run by an automatic self-test, run at least 3 km from every player.

| Level | Adds | Licensed by |
|---|---|---|
| L0 | watch only | (nothing needed) |
| L1 | read-only queries; the self-test | lock held, isolation verdict |
| L2 | speak, release intel, markers, tasks, orders for existing groups | self-test sections A–D |
| L3 | create groups, garrisons, vehicles, objects | section E |
| L4–L5 | operations, plays, transport | designed only |

Sections A–E passed in game on 16 November.

### The control plane (V020P)
- Every relevant loop is shown as ok / NOT AS EXPECTED / UNKNOWN / UNOBSERVABLE; nothing is shown as off without evidence.
- An isolation verdict: ISOLATED / UNKNOWN / NOT ISOLATED. A lock refuses a second agent.
- A census every 60 s raises an alarm on any change to a group, unit, vehicle or waypoint that no action explains. The 13-minute isolation soak recorded **0 unexplained changes**.

### What the final version (V030) keeps
- Duplicate guards, the truth gate and the promise check.
- Honest tasks: only the game completes a task.
- The HQ knowledge boundary.
- No pop-in.
- An operation is built only after the admin says "go".
- The dashboard listens on 127.0.0.1 only.
- Keys are read at run time and never written to logs.

---

## 4. How versions were made and checked

### The copy recipe
Every version was a new folder; old ones were never edited.
1. Stop if the new names already exist or an agent is running.
2. Copy the agent **without** runtime state (databases, logs, screenshots, memory files).
3. Re-point the copy's names (`mission_dir`, database paths, start files).
4. Copy the mission without old command files; change it **only by adding** files and init lines.
5. New agent code goes in a new `zeusNN/` package that wraps the previous one; new mission code goes in `aizeusNN*.sqf`, loaded last.
6. Copy the key line with a script that never shows it; a test proves it appears in exactly one file.
7. After every change, an md5 check proves every earlier version is byte-identical. V021 froze 125 agent files and 49 mission files this way.

### Labels for evidence
- **[ARMA]:** seen in a game.
- **[SIM]:** offline only.
- **[CODE]:** read in source.
- **[U]:** unknown.

A feature counted as working only with **[ARMA]** evidence.

### Test methods that worked
- **Shadow mode:** the AI decides and logs what it *would* do, and cannot send. Structural tests prove the thinking code has no route to the game.
- **Replaying real `.rpt` logs** through fixed code, to confirm a fix without replaying the session. V021 replayed V020P's three real logs and got identical decisions.
- **Host markers** typed during play (`/fun`, `/funend`, `/boring`, `/good`, `/bad`, `/note`), and a **review sheet** afterwards, where each decision is rated good, acceptable, bad or unsafe.
- **`model_check`:** two small model calls before a session prove the key and the model work.
- **Fault injection** offline: 1,000 mixed actions with 20% of replies and 10% of commands dropped, and 0 duplicates allowed.
- **The automatic self-test**, instead of scripted test sessions.
- **An outside architecture review** (12–13 November), which led to the V020P prototype and the V021 design (12 documents).

---

## 5. Designed but never built

More was designed than built. Each item is written up in the project's design documents and could be picked up later.

| Design | What it would add | Why it wasn't built |
|---|---|---|
| **Acting levels L4–L5:** operations, enemy plays, helicopter transport and the AI camera through the action gate | Operations with the same exactly-once guarantees as V021's spawning | V021 was replaced by V022 |
| **Enemy plays that end by themselves:** a lease held in the mission, so a group rests if the agent dies | No group left running a play forever | Same |
| **Constructions and recipes:** e.g. an armed boat, assembled out of sight, probed and stored as a recipe | New tested vehicles and objects with no model-written script | Too many unknown game primitives; attach v2 covered the common case |
| **Schemes:** plans of several steps, each with a precondition, an expected observation and an expiry | A Zeus that plans ahead and revises | Only the one-step case (prepared moves) was built, in V020P |
| **Mod packs** (ACE, TFAR, LAMBS) behind one interface | Mods plug in without touching the core | ACE and TFAR were built as V029 layers instead |
| **Campaign memory** carried between evenings | A war that continues | Per-player memory was built instead |
| **Mines off the road**, known to HQ before players reach them | Real danger, always signposted | Only one signposted IED per op was built |
| **HQ lines from fixed phrasings** | HQ can't invent a position or a count | V022's brain words HQ freely, within the knowledge boundary |
| **Intel shaped by player roles** (no drone reports while a player flies a drone) | HQ fits the group | Built in the prototype only |
| **Busy vs bored quiet** from vehicle, marker and drone activity | Fewer interruptions while players organise | Only as a rule in the prompt |
| **Attention per player group** when the players split up | Each group gets its own attention | Every session was played as one group |
| **The model only words; code owns every story fact** | Coherent stories off script | The final step the project didn't finish |

---

## 6. What the next version should do

In order of what the final game showed:
1. **Code owns every story fact.** The plan creates every story person before play. The live model may word and react, but may not invent people or place markers and bearings during the hunt.
2. **Memory that keeps players but not stories.** Keep per-player memory, but clear past plot (names, places, items) from what the chat brain sees.
3. **A real challenge.** Scale enemy skill or weapons with the player count.
4. **A QRF from the far side**, with a check for stuck vehicles.
5. **The IED announced by code**, not left to the model.
6. **Voice:**
   - lock the speech-recognition language;
   - check a voice's gender against the character;
   - give the general a line budget;
   - batch replies when several players talk at once.
7. **Dashboard orders checked** before they are sent (no empty orders).
8. **The arsenal guard** allows small resupply in the field.
9. **Pick up the most useful designed-only items** above: mines with signposting, intel by player role, busy vs bored, plays that end by themselves.
10. **More playtests with more groups** ([PLAYTESTING.md](PLAYTESTING.md)).

---

## 7. Glossary

| Term | Meaning |
|---|---|
| **Zeus** | In Arma, the human game master; here, the AI that replaces him. In chat, the out-of-character voice in global chat |
| **HQ / Overlord** | The in-character radio officer (Captain Lena Varga), who knows only what HQ could know |
| **NPC** | A character played by the AI: a civilian, an informant, an enemy who talks |
| **Sitrep** | The situation report the mission sends every 8–10 s |
| **Brain / Director** | The model call that decides what Zeus does |
| **Operation controller** | The durable workflow that builds and runs an operation (V018) |
| **Truth gate** | Code that stops the AI from saying something happened unless the game confirms it |
| **Desk** | The gate that granted or refused every change and line (V020P/V021) |
| **Check-in** | A scheduled look by the model, even when nothing changed |
| **HOLD** | A recorded decision to do nothing, with a reason |
| **Prepared move** | A move decided in advance with a trigger ("if they reach Kalithea, move E4"), re-checked when it fires |
| **Stand-down** | A pause while players have fun or fight |
| **Drought** | A dull stretch long enough that Zeus should consider one small move |
| **Veto** | A fixed safety rule that refuses a move (e.g. nothing created in view) |
| **Epoch** | A token that changes every time the mission restarts |
| **Census** | A count of every group, unit and vehicle, compared over time |
| **Set / composition / scene** | A ready-made group of objects (and people) placed together |
| **Diversion / twist** | Something that happens on the way: an ambush, a stranded car, livestock |
| **Lead / hunt / QRF** | A clue site; the search for the target among three buildings; enemy reinforcements |
| **Shadow mode** | The AI decides but can't act; used to test its judgement safely |
| **[ARMA] / [SIM]** | Evidence from a real game / from offline tests only |
