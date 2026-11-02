# AI Zeus for Arma 3: handover (V1 to V012)

As of 2026-11-03

## Overview

AI Zeus replaces the human Zeus in Arma 3 multiplayer. It got there in 14 versions: V1 to V012, plus the V009b DLL bridge. The current build is **Agent_V012** with the mission **AI_ZEUS_TEST_ALTIS_V012**, plus a no-RHS copy of that mission.

A Python agent runs several DeepSeek roles: Director, HQ radio officer, Zeus in global chat, NPCs, task officers and the decoration officer. It reads the mission's `.rpt` log to see chat and events, and sends SQF commands back into the game.

Rules kept throughout:

- Every version gets a new agent folder and a matching mission folder.
- The API key lives only in the agent's own `start_*.bat`. It never goes in other files or on GitHub.
- Use light DeepSeek models (`deepseek-flash`) and keep it efficient: code first, model calls only where judgement is needed.
- Less is more: Zeus should feel like a human player, not a spawner.

## Where everything is

| What | Path |
| --- | --- |
| Current agent | `C:\Users\mahdi\OneDrive\Desktop\Agentic_Ammar\Project\Project\Agents\Agent_V012` |
| Mission (RHS) | `C:\Users\mahdi\OneDrive\Documents\Arma 3\mpmissions\AI_ZEUS_TEST_ALTIS_V012.Altis` |
| Mission (no RHS) | `C:\Users\mahdi\OneDrive\Documents\Arma 3\mpmissions\AI_ZEUS_TEST_ALTIS_NORHS_V012.Altis` |
| Older versions | `Agent_V5` to `Agent_V011` and their missions, kept untouched |
| DLL command folder | `%LOCALAPPDATA%\AIZeus\bridge\` |
| Arma log | `%LOCALAPPDATA%\Arma 3\Arma3_x64_<date>.rpt` |
| Agent logs | `Agent_V012\logs\console_<date>.log` |
| Project notes | Claude project "Arma AI zeus": `so far 1-13`, the playtest notes, this summary |

## Version timeline

Each version fixed what the last playtest showed. Newest first; dates are when each version was built (blank = before the dated notes).

| Built | Version | What changed | Why |
| --- | --- | --- | --- |
| 3 Nov 2026 | **V012** | Eyes (sitreps, combat journal, map knowledge, placement by code, truth check), puppet controller for civilians/hostages, commander plays for enemy groups, sets with people and poses, named people, structured ops + content check, twist deck, clean memory, helicopters that really land | The V011 playtest: invented enemies, empty vehicles as enemies, AA next to HQ, empty checkpoint, "Yannis" was Petros, intel in the street, hovering helicopter called landed, building search broken, Arma crash |
| 29 Oct 2026 | **V011** | Location knowledge (find_spot, move_vehicle, "bring my heli here"), decoration v3 presets, map drawing, attach anything, no exact enemy numbers, Greek civilians on Altis, surrender by talking | The V010 playtest: helicopter moved far away, decoration never ran, "Ya Allah" on Altis, HQ gave exact counts |
| 27 Oct 2026 | **V010** | Stateless DLL in the game folder (4 delivery channels, no mod), chat from every player, rescue flow, action rulebook, checked shortcut, tactics officer (LAMBS), decoration v2, 14 prebuilt skills | Fix alt-tab for good; consistent actions; fast simple requests; smarter enemies |
| 25 Oct 2026 | **V009b** | First @AIZeus DLL bridge, file bridge kept as fallback, diagnostics | Replies only arrived after alt-tab |
| ~23 Oct 2026 | **V009** | Buildings first, ambience officer, hostages / intel / hold actions, default tool library, cost rules, wishlist, thinking only when needed, background mode | V008: weak locations and immersion, skill builder failures |
| after 18 Oct 2026 | **V008** | SQLite world registry, general tools (spawn anything, properties, teleport, smite), god mode, model router, comms batching and compression, Zeus that texts like a human | V007: hallucinated places, callouts |
| | **V007** | Duplicate guard, nearby help, en-route encounters, map markers, quiet radio, any AI answers on direct chat | V006: duplicate medic, overloading |
| | **V006** | Task board, code verifier, task officers, pacing governor, mission designer, human HQ persona | V5: comms didn't reach the Director, empty promises |
| | **V5** | Fast EachFrame importer, roles (HQ, Zeus, NPC, game master), D&D-style actions | Speed and roles |
| | **V1-V4** | Basic Zeus, file bridge, skills DSL, chat | First working loop (V1 on Claude, V2 onward on DeepSeek) |

## Playtests and what they led to

The best score so far is 6/10, for V008. The V010 playtest proved the delivery fix works; the V011 playtest produced the V012 list.

| Playtest | Result | Main problems | Led to |
| --- | --- | --- | --- |
| V011 (2 Nov, 74 min, 2 players, $0.24, RHS) | DLL bridge solid; Telos assault, intel chain, diversion, liaison rescue worked | Building search broken (script error); invented enemies; empty vehicles as enemies; AA next to HQ; checkpoint with nothing; "Yannis" was Petros; civilian never walked; intel in the street; hovering helicopter called landed; designer cut off; Arma crash (tbb4malloc) | V012 |
| V010 (28 Oct, 85 min, 2 players, $0.25) | No alt-tab problem; chat from both players arrived | allowGetIn crash (civilians never boarded); hostage op built from plain civilians + a laptop prop; "Telos is clear" before anyone went; 18 min to move one helicopter; requests on global chat missed the shortcut; enemy replies failed; respawn treated as dead; non-admin bypassed the rulebook; "Ya Allah" on Altis; exact enemy counts | V011 fixes + new features |
| V009b | DLL blocked with BattlEye on; heartbeat died with it off | Alt-tab still needed | V010 stateless DLL in the game folder |
| V008 | **6/10** | Good enemy layout; weak locations and immersion; skill builder failures | V009 buildings, ambience, default tools |
| V007 | Callouts reached HQ | Hallucinated places | V008 registry |
| V006 | 5/10 | Duplicate medic, overloading | V007 duplicate guard, quiet radio |
| V5 | - | Comms didn't talk to the Director; empty promises | V006 task board + verifier |

The friend's v9.1 build was also analysed (why it is fast). Its shortcut and per-player limits went into V010, but every shortcut request still passes code checks.

## How the final version works

The mission writes chat and events to its log; the agent reads it and sends SQF back through the DLL in the game folder. Code answers most things for free, and the DeepSeek roles step in only for conversation, planning and judgement.

```
Arma 3 mission (server)                      Python agent (zeus_v011.py)
-----------------------                      ----------------------------
Chat and game events     -- reads the log -->  Code first ($0)
  written to the .rpt log                        shortcut, action rulebook, tactics officer
                                                 auto-dressing, enemy-number and culture guard
                                               Chat agent
                                                 HQ on the radio, Zeus in global chat, NPCs nearby
Command importer         <-- via the DLL ----  Director
  runs agent commands,                           orders, operations and escalations
  polled every 0.2 s                           Task officers and verifier
                                                 plan where, act, then code measures it in game
V011 mission scripts                           Decoration officer and map drawer
  spots, presets, map,                           presets with keep, remove or add; briefing markers
  attach, surrender check                      World registry (SQLite)
                                                 who and what exists, characters, events
```

A request goes to the code-first layer first; only what it can't rule reaches the chat agent, the Director or a task officer, and the verifier then checks the result in the game.

### Key code

- `zeus_v011.py`: tools, model loop, Director, chat agent, dispatch, app.
- `zeus5/`: runtime (bridge, log reader, world state, config), skill DSL and library.
- `zeus6/`: task board, verifier, governor, task officers, mission designer, persona.
- `zeus8/`: model router, registry, comms context, voices.
- `zeus9/`: buildings, hostages, intel, compositions, ambience officer, cost rules.
- `zeus10/`: DLL delivery, action rulebook and desk, checked shortcut, tactics officer, 14 skills.
- `zeus11/`: presets (`presets.json`), decoration officer, map drawer, enemy-number blur, culture guard, attach rules, V011 tools.
- `zeus12/`: eyes (sitreps, journal, truth check), tools12 (place_for, build_set, pose, puppet, group_play + fixes), sets (`sets.json`), commander, twists, ops, memory12, decor12.
- Mission: `aizeus*.sqf` by version; `aizeus11.sqf` holds the V011 functions, `aizeus12*.sqf` the V012 ones; `init.sqf` loads them in order.

## What's in V011

V011 is V010 plus the playtest fixes and six new features. 244 offline tests pass; it has not been played in Arma yet.

| Feature | What it does | Decided by |
| --- | --- | --- |
| Location knowledge | Puts a vehicle in front of a player, by a road, on a free helipad, at the airfield, parked by a building, on open ground, or back where it was. Spots more than 1.6 km away are refused. | Code (SQF spot finder) |
| Decoration v3 | 27 preset compositions in `zeus11/presets.json`. The officer keeps a preset, or removes optional items / adds up to 3 props. Hostage sites, garrisons, defended spots and objectives are dressed automatically, with guards animated. | LLM for an ambience call; code for auto-dressing ($0) |
| Map drawing | Up to 6 markers, 80 m apart, fixed colours, no numbers. Suspected enemy areas only after intel, broad and offset. Removed when the task or operation ends, the target moves, or a player says "clear the map". | One small LLM call + code rules |
| No exact enemy counts | "6 enemies" becomes "a group of enemies" in every radio, Zeus and NPC line. Agents see only enemies the players know about. | Code |
| Greek civilians | Altis, Stratis and Malden locals are Greek Orthodox; phrases like "Ya Allah" are rewritten. | Prompt + code |
| Attach anything | Any object or vehicle, upside down or sideways, on top, behind, or under a helicopter. Weight decides who can: 1 person up to 150 kg, 2 up to 400 kg, 4 or a truck up to 1.5 t, a repair truck or helicopter up to 12 t. | Code |
| Surrender by talking | An enemy group gives up when it is half dead or outnumbered and under pressure. | Code |

Playtest fixes: civilians board vehicles again, script errors are no longer reported as "paused", hostages and intel must use the real tools, set-up tasks aren't called cleared, enemy soldiers can answer and don't hear HQ's radio, respawns are noticed, long lines are trimmed, the rulebook can't be bypassed with `@zeus`, startup warnings are one line, and the shortcut now covers global chat.

**No-RHS mission.** `AI_ZEUS_TEST_ALTIS_NORHS_V011.Altis` holds all the V011 scripts with your own vanilla `mission.sqm` (4 players, Zeus module, a shelter). Nothing in the agent or scripts needs RHS. `config.json` now points `mission_dir` at it; change it back to `AI_ZEUS_TEST_ALTIS_V011.Altis` for the RHS mission.

New config switches (all on by default): `fuzzy_enemy_info`, `map_draw`, `location_tools`, `surrender_talk`, `auto_decorate`.

## What's in V012 (built 3 Nov 2026, not played yet)

Built from the V011 playtest of 2 Nov (`claude/playtest_V011_2026-11-02.md` in the Claude project) and the V012
proposals. New code: `zeus12/` (agent) and `aizeus12.sqf`, `aizeus12_eyes.sqf`, `aizeus12_cmd.sqf` (mission).

| Part | What it does | Decided by |
| --- | --- | --- |
| Eyes | Sitreps per player every 8 s (place, building, vehicle seat, looks at, who sees whom, health/ammo, activity, parked vs crewed vehicles); combat journal (weapon, range, headshot, aware); map survey; `place_for` spots with reports | Code (SQF) |
| Truth check | No invented enemies, no "wheels down" while hovering, no "team down" while alive; danger hints only with a real unseen enemy within 150 m | Code |
| Puppet controller | Civilians / hostages / prisoners: follow, lead, goto, board, hands up, captive... clean transitions; movement confirmed before an NPC may promise it | Code (SQF loop) |
| Commander | Enemy groups near players: bound, flank, ambush, hunt, fall back, sniper relocate, clear building - from what they know | Code |
| Sets | 12 compositions with posed people and manned guns (`zeus12/sets.json`), placed on roads / ridges / cover; `pose` tool; decoration officer adds people | Code + LLM for decoration |
| Structure | Op types + arc, short designer answer, content check, twist deck (~1 per 15 min) | LLM for the design, code for the rest |
| Fixes | Building search (aizeus9 l.34), group keys for people (aizeus5_effects l.59), names at spawn, one transport per pickup, intel on tables, HQ exclusion 1200 m, clean memory, newest-message answers, legacy importer off, mission folder auto-check | Code |

New config sections: `eyes`, `placement`, `commander`, `twists`, `puppet`; features `eyes`, `truth_gate`,
`puppet_gate`, `commander` (on), `tactics` (off - the commander replaces it).

Check first in the V012 playtest:
- [ ] `mission: V012 loaded` appears; no script errors from aizeus12*.sqf
- [ ] /eyes shows sensible sitreps; empty vehicles listed as parked
- [ ] A civilian told to lead/follow really walks; a freed hostage follows and boards
- [ ] A checkpoint set stands across the road, guards posed, the MG manned
- [ ] A helicopter transport lands and stays down while you board; HQ waits for touchdown
- [ ] The commander's plays (`/plays`) look fair - flanks and ambushes, not wall-hacks
- [ ] Twists come rarely and fit (`/twists`)
- [ ] Arma stays stable (the V011 crash was in tbb4malloc; the 10,000-warning spam is gone now)

## How to run it

1. In the Arma 3 Launcher: untick the old @AIZeus mod, turn **BattlEye off** (host only; other players can keep it on), keep `-filePatching`, and close Arma.
2. Run `Agent_V012\start_v012.bat` first. It copies the DLL into the Arma 3 folder and links the command folder.
3. Start Arma and host `AI_ZEUS_TEST_ALTIS_V012` or `AI_ZEUS_TEST_ALTIS_NORHS_V012` (match `mission_dir` in `config.json`).
4. The console should say `bridge: orders now arrive via the aizeus DLL`.

In game:

- Side or group chat goes to HQ, global chat goes to Zeus, and direct chat goes to the nearest person.
- `*action*` is ruled by code when it is physical.
- `@zeus <order>` sends an order to the Director.
- Simple requests (a car, a crate, a medic, "bring my heli here", "clear the map") are answered by code in about a second.

Run only one agent at a time; `run_tests.bat` runs the offline tests.

## Open risks and what to test next

The V011 mission scripts are lint-checked and tested offline, but have never run in Arma. Check these first in the next playtest:

- [ ] Attach offsets on odd models, and upside-down vehicles on truck beds
- [ ] Helipad and airfield spots found on Altis (helipad objects, secondary airports)
- [ ] Auto-dressing next to garrisons doesn't block doors
- [ ] The map drawer picks good points and clears them on time
- [ ] Enemy soldiers answer on direct chat; a surrender call works
- [ ] Civilians and freed hostages board vehicles
- [ ] No-RHS mission: with no vehicles at base, transports spawn a helicopter instead

After a playtest, collect the console log from `Agent_V012\logs` (and the `.rpt` if possible) for review.

Ideas noted but not built yet: persistent player profiles and reputation (play style, skill, what they did before), speech-to-text, and more tools from `wishlist.json` after each playtest.
