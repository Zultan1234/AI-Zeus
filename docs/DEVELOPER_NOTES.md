# Developer notes: the code, the console, and Arma pitfalls

For anyone who wants to read, change or extend the code. Start with the architecture in the README (section 4) and [DESIGN.md](DESIGN.md).

## Contents
1. [How the code is layered](#1-how-the-code-is-layered)
2. [Agent packages](#2-agent-packages)
3. [Mission files](#3-mission-files)
4. [Console commands](#4-console-commands)
5. [Adding a version or a tool](#5-adding-a-version-or-a-tool)
6. [SQF and Arma pitfalls we learned the hard way](#6-sqf-and-arma-pitfalls-we-learned-the-hard-way)

---

## 1. How the code is layered

Each version wraps the one before it instead of editing it:

```
zeus_v030.py ─► zeus30 (install) ─► zeus29 ─► … ─► zeus22 (one brain) ─► zeus_v020.py (tools, model loop, app)
                                                                              └─ zeus5 … zeus18 (older services)
```

- `zeus_v020.py` holds the tool schemas (`T`), the tool implementations, the model loop and the app.
- Each later package's `install()` or `appNN.py` patches or extends what came before, then calls the previous version.
- The final tool set is the base `T` plus what each package adds; see [TOOLS.md](TOOLS.md).
- The mission works the same way: `init.sqf` loads every `aizeusNN*.sqf`, oldest first, and each later file may override functions from earlier ones (saving the old one first, e.g. `AIZ13_fnc_xV12 = AIZ12_fnc_x;`).

The cost of this design, which the outside review called "versions are the architecture": you sometimes have to read several layers to find what a tool really does. The benefit is that old versions stayed byte-identical, so every change could be undone.

## 2. Agent packages

| Package | What's in it |
|---|---|
| `zeus5` | Runtime: Bridge, RptTail (log reader), WorldState, Memory, Trace, config; the skill language, simulator and SQF checker |
| `zeus6` | Task board, verifier, governor (pacing), task officers, mission designer, persona |
| `zeus8` | Model router, world registry (SQLite), live sync, comms context, voices |
| `zeus9` | Buildings, hostages, intel, hold actions, ambience officer, cost rules |
| `zeus10` | DLL delivery, action rulebook, shortcut (quick requests without a model call), tactics officer, skills |
| `zeus11` | Attach, culture (Greek names and churches on Altis), decoration presets, fuzzy enemy counts, map drawing |
| `zeus12` | Eyes (sitreps, combat journal, truth gate), commander plays, sets, operations, twists |
| `zeus13` | Quick requests (`quick.py`), town life, promise check, travel twists |
| `zeus14` | 2,461 compositions, site database, factions, operation record, claims, actions, vision, pacing |
| `zeus15` | Ground awareness (scene manifests, standing spots, area map), vehicle placement |
| `zeus16` | The AI camera (picture-in-picture, cropped from a screenshot) |
| `zeus17` | Friendly Zeus voice, flexible locations |
| `zeus18` | Operation controller (SQLite workflow), binding to map sites, outbox and claim guard, tool bundles |
| `zeus22` | **One brain**, operation file, planner, HQ knowledge boundary, player memory, guards |
| `zeus23` | Map-feature survey, directions, attachment ledger, no pop-in |
| `zeus24` | Attach v2, one task at a time, secret people |
| `zeus25` | Diversions owned by code, `give_kit`, `/note` |
| `zeus26` | Honest tasks, travel rules, enemy accuracy |
| `zeus27` | Web dashboard, map image, token tally, voice-agent link |
| `zeus28` | Code-owned layout, the general's briefing, time and approach, NPC voice range |
| `zeus29` | ACE and TFAR layers, the hunt (shell game), commander briefing flow, plan fixes |
| `zeus30` | Group-sized budgets, QRF, road home, search circles, fresh stories, unreliable people |

Runtime files (git-ignored, made on first run): `logs/`, `memory/players/`, `ops_v030.db`, `world_v030.db`, `zeus_trace.jsonl`, `comms_memory.json`, `operations/*.plan.*`.

## 3. Mission files

| Files | What |
|---|---|
| `init.sqf`, `initPlayerLocal.sqf` | Load everything in order; hook the chat |
| `aizeus3_*`, `aizeus4_chat`, `aizeus5_*` | Core runtime, telemetry, chat, command importer, effects, forces |
| `aizeus_*.sqf` | Shared helpers: actions, content, events, metrics, tactics, world |
| `aizeus6`–`aizeus11` | One file per version: early features |
| `aizeus12*.sqf` | Puppets, poses, sets; eyes (sitreps, journal); commander plays |
| `aizeus13*.sqf` | Clear ground, travel twists, cover; town life and sounds |
| `aizeus14`–`aizeus16` | Building facts, site scan, compositions, factions; scene manifests and placement; the camera panel |
| `aizeus18.sqf` | Read-only helpers for the operation controller |
| `aizeus23`–`aizeus30` | No pop-in, attach v2, diversions, building fill, layout, briefing, hunt, ACE (`aizeus29_ace.sqf`), TFAR, QRF |
| `sounds/` | Optional `.ogg` town sounds (see its README) |

The RHS and no-RHS missions have the same scripts; only `mission.sqm` differs.

## 4. Console commands

Type these in the agent window. Plain text (no `/`) is an order, carried out literally.

| Command | What |
|---|---|
| `/op plan` | Make a plan from `operation.json` (`/op plan events`: new events, same story) |
| `/op start`, `/op events`, `/op event E3`, `/op brief`, `/op hq`, `/op file` | Run the plan; list or fire events; show the briefing and what HQ knows; reload the file |
| `/op [status\|approve\|go\|cancel\|list\|jobs\|messages\|requests]` | The operation controller |
| `/note <text>`, `/notes` | Save a note for the developers; list them |
| `/status /orders /tasks /plan /features /trace /quit` | General |
| `/eyes /journal /plays /twists /life /quick` | Sitreps, combat journal, commander plays, twists, town life, quick requests |
| `/sites /comps /record /look /factions /pacing /actions` | Map sites, compositions, operation record, camera, factions |
| `/scene /area /cam` | Scene contents, area map, AI camera |

**In game:** global chat → Zeus; side or group chat → HQ; direct chat → the nearest person; `*action*` → judged by the rulebook; `@zeus <order>` → an order. Admins listed in `config.json` give literal orders.

## 5. Adding a version or a tool

- **A new version:** follow the copy recipe in [DESIGN.md, section 4](DESIGN.md#4-how-versions-were-made-and-checked):
  - a new `zeusNN/` package that wraps the previous version;
  - a new `aizeusNN.sqf` plus `aizeusNN_init.sqf`, loaded last from `init.sqf`;
  - a new `tests/test_v0NN.py`.
- **A new tool:**
  1. add its schema (name, description, `input_schema`) to a `T`-style dict in your package;
  2. write the implementation, which checks its arguments against the game before sending SQF;
  3. register both in `install()`;
  4. end the tool's reply with what the game confirmed, never what was intended;
  5. add an offline test with the fake game (`tests/fake27.py` and earlier harnesses).
- **Offline tests:** `python -m unittest discover -s tests -p "test_v0[23]*.py"` (182 pass).

## 6. SQF and Arma pitfalls we learned the hard way

- `forEach [..] select {..}` parses as `(forEach ..) select ..`. Always write `forEach ([..] select {..})`.
- `_forEachIndex` doesn't exist inside `select {}` or `apply {}`; use a `forEach` with an `if`.
- Avoid `exitWith` inside nested `if … then {}` blocks in a loop; restructure with `if`.
- `params` on `call` unpacks array arguments. Pass `[[...]]` when a function takes one array.
- An empty vehicle's `side` is sideUnknown. A unit's `side` turns ENEMY after team kills, so use the group's side.
- Arma doesn't see new files in the mission folder while the game has focus (the "alt-tab bug"); that's why commands go through the DLL.
- The host needs BattlEye **off** for the DLL; other players can keep it on.
- `DIRECTOR_SYS` in `zeus_v020.py` is `.format()`ed, so literal braces must be doubled: `{{ }}`.
- To override a mission function, save the old one first, then redefine it. Loops that call functions by name pick up the override.
- A mission saved with mod classes silently drops them when the mod is missing, and the player spawns at [0,0]. That's why the no-RHS mission exists.
- Known harmless noise: the RHS `HitEngine` script error comes from an RHS model, and about 50 "not found" warnings appear at start.
- `sqflint` doesn't know many newer SQF commands (`createHashMapFromArray`, `fileExists`, `findIf`, `getOrDefault`, `isNotEqualTo`…). Add them to its database before linting, and test that a deliberate syntax error is still caught.
