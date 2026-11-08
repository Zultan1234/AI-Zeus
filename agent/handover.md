# AI Zeus for Arma 3: handover (V1 to V020)

As of 2026-11-08. **Read this first** in any new session. It replaces the older handovers (`AI_Zeus_HANDOVER.md`,
`Another text`, the V011/V012 `handover.md`). Playtest notes and build notes live in the Claude project "Ai_zeus"
under `claude/`.

---

## 1. What the project is

AI Zeus is an AI game master for Arma 3 multiplayer. It replaces the human "Zeus" player, the person who normally
spawns enemies, runs missions and plays characters live.

- **Agent:** a Python program on the host's Windows PC, next to Arma.
- **Arma → agent:** the mission writes chat, events and a heartbeat to Arma's `.rpt` log (`diag_log`). The agent tails
  that log. Events are JSON lines tagged `AIZ5_EVT`, chunked when long.
- **Agent → Arma:** the agent writes SQF. It reaches the game through a stateless DLL (`aizeus_x64.dll`) in the Arma 3
  folder (`callExtension`), via the command folder `%LOCALAPPDATA%\AIZeus\bridge\`. The mission polls every 0.2 s.
  Replies come back through `bridge.query(expr)`. The old `-filePatching` file bridge is the fallback.
- **Brain:** DeepSeek roles (`deepseek-flash`):
  - **Director:** plans, orders and escalations; thinking is on only here.
  - **HQ:** the radio officer, Captain Lena Varga, callsign "Overlord".
  - **Zeus:** global chat, texts like a human ("u", "wym").
  - **NPCs:** answer on direct chat.
  - Also: task officers, the mission designer, the decoration officer and the map drawer.
- **Design rule:** use code first ($0) and call a model only where judgement is needed. Less is more. Zeus must feel like
  a human player, not a spawner.

## 2. The user and his rules (always follow)

- The user is Mahdi, in Beirut (UTC+2), on Windows. His PC is "legion5". He plays with a friend, "amsid".
- **Every version gets a new agent folder and a matching mission folder** (`Agent_V0NN` + `AI_ZEUS_TEST_ALTIS_V0NN`
  + `..._NORHS_V0NN`). Old versions stay untouched.
- **The API key lives only in the agent's own `start_*.bat`.** Never read it out, print it, copy it into other files,
  logs, docs or GitHub. To make a new version's start bats, copy the old ones on the PC with `sed` (v014→v015); never
  pass their content through the conversation. Check with `grep -rnoE "sk-[A-Za-z0-9]{16,}"` before packaging.
- Use light DeepSeek models (`deepseek-flash`). The user wants to stay on DeepSeek.
- Keep the prompt prefix stable (caching), use thinking only for new orders and escalations, and skip idle cycles.
- **When the user says "just analyze / take notes / don't do anything", don't change code.** Write the notes to the
  project (`claude/playtest_<version>_<date>.md`) and reply.
- Only one agent runs at a time.

## 3. Current state

- **Latest build: V020** (9 Nov 2026): V019 + hotfix - the op hung in PLANNING (`TypeError int(None)`: an optional
  'force' element had required=None); a step that crashes 3x now FAILS the op with a message. `Agent_V020`, missions
  `..._V020`, `ops_v020.db`. 447 offline tests pass; the real 9 Nov plan was replayed offline with the real tools to ACTIVE.
- **V019** (9 Nov 2026): V018 + fixes from its first session (`claude/playtest_V018_2026-11-09.md`): only map
  landmarks can be mandatory (a bakery is a dressed house), model-call limit per operation, status questions never start
  ops and never come back empty, retry / change after a failure goes through the controller, outbox exempt from the
  duplicate guards. Agent `Agent_V019`, missions `..._V019`, db `ops_v019.db`. 445 offline tests pass.
- **V018** (built 9 Nov 2026), played once (16 min, failed to build an op - fixed in V019): the OPERATION CONTROLLER
  (`zeus18/`, `aizeus18.sqf`; full design, tests and checklist in `claude/V018_build.md` = `Agent_V018\V018_HANDOVER.md`;
  work log `claude/V018_progress.md`). Operations are a durable SQLite workflow (`ops_v018.db`): request -> idea ->
  approver says go -> plan + site/character binding -> tracked idempotent jobs -> checks -> briefing -> live -> debrief.
  Console `/op`. 434 offline tests pass.
- **V017** (8 Nov): V016 plus a friendly Zeus voice (`zeus17/voice17.py`),
  replies that always reach the game (text after ask_director; a final answer round), locations that accept V2 / C5 / A4 /
  bare grids (`zeus17/tools17.py`), two looks per player request, and a narrower camera lens.
- **V016** (8 Nov) added the AI camera by crop capture (`claude/V016_build.md`). It was played on 8 Nov: the camera works
  (`claude/playtest_V016_2026-11-08.md`).
- **Tool and structure map:** `claude/tools_and_structure_V017.md` (107 tools by role and job; the op pipeline; overlaps).
- **Previous build: V015** (built 8 Nov 2026). V014 was played on 8 Nov (`claude/playtest_V014_2026-11-08.md`).
  - Agent: `Agent_V015`.
  - Missions: `AI_ZEUS_TEST_ALTIS_V015.Altis` (RHS) and `AI_ZEUS_TEST_ALTIS_NORHS_V015.Altis` (vanilla; only `mission.sqm`
    differs).
- **Tests:** V020: 447 offline tests pass (4 skipped). The V015 / V016 mission scripts are sqflint-clean.
- **R2T camera (AI's own camera):** `extension/aizeus_r2t_x64.dll` (source `mod_src/aizeus_r2t.c`, built with zig
  `python -m ziglang cc -target x86_64-windows-gnu -shared -O2 -s`). Game functions found with GetProcAddress on the game
  exe (`RVExtensionGLock` -> guard, vtable[0] = ReleaseLock; `RVExtensionGGetR2TTexture(name, onResult)`), device from the
  texture, staging copy -> BMP. Mission rig `AIZ15_fnc_r2tShot` (camera + a 3 px RscPicture so the texture is drawn, waits
  for lastSeenFrameID). Tested 5 times on 8 Nov: it never delivered a usable picture (see `claude/handover_r2t.md`). Off
  (`vision.r2t: off`); V016 replaces it with the crop capture.
  The wiki text (Game Functions / Context / Feature Flags) was pasted by the user on 8 Nov - the page is behind Cloudflare.
- **New host requirements (V014):** `pip install mss pillow`; Arma in Windowed or Borderless mode (screenshots).
- `config.json` `mission_dir` points at the RHS V020 mission. If the other mission is hosted, the agent notices from
  the `AIZ12_MISSION` log line and switches folders by itself.
- **Best playtest score so far:** 6/10, for V008.
- **Bridge:** solid since V010, but it flapped between channels in the V013 playtest (not seen in the V014 playtest). The host needs
  BattlEye **off**; other players can keep it on.
- **AI camera (V016, replaces the R2T read-back):** the mission shows the camera picture ~1 s in a small framed box
  bottom-right (`AIZ16_fnc_camShow`), the agent screenshots and crops it (`zeus16/camera16.py`, frame colour magenta/cyan
  per shot). Build phase (players far / op being set up) = checks freely; play phase = only after placements, never in a
  fight, 1 per 90 s; chat roles may `look` only after a player asks. Placement tools end with a CAMERA CHECK line.
- **Next step:** a V020 playtest with the checklist in `claude/V018_build.md` section 7.

## 4. Paths

| What | Where |
| --- | --- |
| Agents root | `C:\Users\mahdi\OneDrive\Desktop\Agentic_Ammar\Project\Project\Agents\` |
| Current agent | `...\Agents\Agent_V020` (`zeus_v020.py`, `start_v020.bat`, `start_v020_background.bat`, `stop_v020.bat`, `zeus_console.bat`, `run_tests.bat`, `config.json`, `logs\console_<date>.log`) |
| Missions | `C:\Users\mahdi\OneDrive\Documents\Arma 3\mpmissions\` |
| Arma log | `%LOCALAPPDATA%\Arma 3\Arma3_x64_<date>.rpt` (`C:\Users\mahdi\AppData\Local\Arma 3`) |
| DLL command folder | `%LOCALAPPDATA%\AIZeus\bridge\` |
| Runtime files (per agent, not code) | `zeus_memory.json`, `zeus_tasks.json`, `comms_memory.json`, `zeus_trace.jsonl`, `world_v0NN.db`, `zeus_v0NN.db`, `wishlist.json`, `orders_inbox.txt`, `zeus.pid` |
| Old GitHub-ready copy | `Agents\AI-Zeus-GitHub` (V007 era, no key) |

## 5. How Claude has been working on it (workflow)

- **Reaching the PC:** the session is linked to the user's computer through the Claude desktop app. The device shell sees
  connected folders under `$HOME/mnt/<name>`: `Agents`, `mpmissions`, `Arma 3` (the AppData log folder), `Agent_V011`,
  and `AI_ZEUS_TEST_ALTIS_V011.Altis`.
  - If the folders are missing, ask for access to them (`device_request_folder_access`).
  - Deleting needs `device_request_delete_permission` (ask once per session).
- **Working copy:**
  - `/home/claude/w` in the cloud container is a git repo holding `Agent_V0NN` and `AI_ZEUS_TEST_ALTIS_V0NN.Altis`
    (RHS only). The container is reclaimed when idle, so it may be gone in a new session.
  - Before building, **compare hashes** of the PC copy against the container copy. The PC is the source of truth; the
    user may have edited files.
  - If the container copy is gone, stage the files from the PC (`device_stage_files`, max 50 per call), or tar them on
    the PC into a connected folder and stage the tar.
- **Building a new version:**
  - Copy the folders, rename `zeus_v0NN.py` and the bats, and update `config.json`: `mission_dir`, `db_path`,
    `world_db`, `start_bat`.
  - Fix the test imports and mission names in `tests/`.
  - Put new agent code in a `zeus<NN>/` package that subclasses or wraps older ones. Put new mission code in
    `aizeus<NN>*.sqf`, loaded last from `init.sqf` by `aizeus<NN>_init.sqf`.
- **Delivery to the PC:**
  1. In the container, `tar -czf /mnt/user-data/outputs/x.tgz` the clean folder (no `__pycache__`, `.db`, logs or
     runtime JSON).
  2. `device_commit_files` it into a connected folder.
  3. On the PC, `mkdir` + `tar -xzf`, create the start bats with `sed` from the previous version's, and copy the NORHS
     `mission.sqm` from the previous NORHS mission.
  4. Remove the temporary tars, then verify the md5s of a few files.
- **Tests:** `cd Agent_V0NN && python -m pytest -q tests`. Each version adds `tests/test_v0NN.py`, which reuses the
  previous version's harness (`H12` / `H13`, fake mission handler, `SENT` list of SQF sent).
- **SQF lint:** `bash /home/claude/tools/lint.sh file.sqf` wraps `sqflint`, filters noise, and reports "LINT CRASH" if
  sqflint itself dies.
  - sqflint doesn't know newer commands. They were added to
    `/usr/local/lib/python3.13/site-packages/sqf/database.py`: `addonfiles`, `alladdonsinfo` (as `NullExpression`) and
    `getmodelinfo`. Earlier sessions also added others (e.g. `checkAIFeature`, `getMissionPath`, `diag_tickTime`).
  - V016 session (fresh container) re-added: `createhashmap(fromarray)`, `fileexists`, `findif`, `get`, `getordefault`,
    `getroadinfo`, `isgamefocused`, `isnotequalto`, `keys`, `configof`, `ispipenabled`, binary `checkaifeature`. A quick
    way to find missing ones: compare all non-`_` identifiers in the .sqf files with `sqf.database.EXPRESSIONS` keywords.
  - V015 added a unary `createvehiclelocal` (sqflint crashed with a TypeError on it).
  - The container resets, so re-add them and recreate `lint.sh` when needed. Test that a deliberate syntax error is
    caught.
- **Logs from a playtest:**
  - The agent console log is in `Agent_V0NN\logs\`. The `.rpt` is in the `Arma 3` folder.
  - Read them on the PC with grep/sed through the device shell; the files are large.

## 6. Architecture

```
Arma 3 mission (server)                      Python agent (zeus_v015.py)
-----------------------                      ----------------------------
Chat + events (journal, puppet, play,  --.rpt-->  Code first ($0): quick requests (Shortcut13), action rulebook,
  transport, life...) -> .rpt log                  commander plays, twist deck, town life, decoration auto-dress,
                                                   truth gate + promise check, verifier
Command importer (DLL, 0.2 s)          <--DLL---  Chat agent: HQ (radio), Zeus (global), NPCs (direct)
Eyes: sitreps every 8 s, combat journal            Director: orders, operations (designer + PhaseRunner), escalations
Puppet controller loop (1 s)                       Task officers -> verifier checks the game
Commander loop (1.5 s), dig-in loop (6 s)          Decoration officer, map drawer
Sets on clear ground, scatter                      Registry (SQLite): entities, characters, events
Town life manager (8 s)                            Memory (clean start), TopicGuard, trace / cost
```

### Code map (agent)

| Module | What |
| --- | --- |
| `zeus_v015.py` | Tool schemas `T`, `ToolsBase`, `run_llm` (the model loop; returns `{text, spoke, used}`), Director, ChatAgent, dispatch of mission events, `build()` + `wire_v0NN()`, `run_app`, console. Final class: `class Tools(Tools15, Tools14, Tools13, Tools12, ToolsBase)` (MRO matters: newest mixin first). `DIRECTOR_SYS` is `.format()`ed, so **braces in it must be doubled** `{{ }}`. |
| `zeus5/` | Runtime: Bridge, RptTail, WorldState (`players()`, `places`, `resolve`, `base`), Memory, Trace, config; skill DSL (`dsl.sqf_value/sqf_str`). |
| `zeus6/` | Task board, verifier (criteria types incl. `group_cleared`, `transport_stage` + location), governor, task officers, designer (`validate_plan`, `PhaseRunner`), persona. |
| `zeus8/` | Model router, registry (`entities`, `characters`, `events`; `lookup`, `add_character`), comms context, voices. |
| `zeus9/` | Buildings, hostages (`hostage_situation`), intel, hold actions, compositions, ambience officer (cleanup), cost rules / wishlist. |
| `zeus10/` | DLL delivery, action rulebook/desk, shortcut (quick path), tactics officer (off), skills. |
| `zeus11/` | Presets (`presets.json`), decoration v3, map drawer (`MUST_KINDS` always drawn), enemy-number blur, culture guard, attach, location tools. |
| `zeus12/` | Eyes (sitreps, journal, TruthGate), tools12 (`place_for`, `build_set`, `pose`, `puppet`, `group_play`, name injection via thread-local `_q`), `sets.json` (12 sets), commander, twist deck, ops (op types + content check), memory12, decor12. |
| `zeus13/` | V013: `quick.py` (Shortcut13), `twists13.py` (travel twists), `life.py` (TownLife), `truth13.py` (TruthGate13 + PromiseGuard), `tools13.py` (Tools13 mixin), `commander13.py`, `decor13.py`, `ops13.py` (DESIGNER_V13, validate_plan13, PhaseRunner13). |
| `zeus14/` | V014: `library.py` + `compositions.json` (scenes), `sqe.py`, `cfgparse.py`, `sites.py` (SiteDB, `ctx["sites"]`), `oprecord.py` (OpRecord + PromiseGuard14), `claims.py`, `actions.py`, `vision.py`, `pacing.py`, `creative.py`, `factions.py`, `ops14.py` (validate_plan14, PhaseRunner14), `twists14.py`, `tools14.py` (Tools14: `build_scene`, `sites`, `compositions`, `look`, `passive`, `set_faction`, `build_course`, `describe_building`). Composition library is `ctx["comps"]` (`ctx["library"]` is the skill library). |
| `zeus18/` | V018 services: `store.py` (OpStore SQLite), `controller.py` (OperationController lifecycle, jobs, binding, checks, briefing), `binding.py`, `premise.py`, `comms.py` (Outbox, ClaimGuard), `vision18.py` (Inspector), `bundles.py` (Director tool bundles), `tools18.py` (thin router). Final class `Tools(Tools18, Tools17, ...)`. Tests: `tests/test_v018.py` + `tests/fake18.py`. |
| `zeus17/` | V017: `voice17.py` (friendly Zeus prompt + persona), `tools17.py` (Tools17: `_loc` resolves V/P/N keys live, C scenes, A area ids, bare grids). Final class `Tools(Tools17, Tools16, ...)`. |
| `zeus16/` | V016: `camera16.py` (`capture_window`, `find_panel`, `CamPolicy`, `Vision16`), `tools16.py` (Tools16: CAMERA CHECK after place/move/replace vehicle, `expect` / `verify` args, look gated for chat roles, op set-up marker). Final class `Tools(Tools16, Tools15, ...)`. |
| `zeus15/` | V015: `tools15.py` (Tools15: `scene_detail`, `move_to_spot`, `area_map`, `place_vehicle`, `replace_vehicle`; build_scene manifest + size, vehicle clip check, honest lookup, faction guard, look at), `ground.py` (`Ground` = `ctx["ground"]`: scene manifests, area map text, unit fixes), `vision15.py` (`Vision15`: AI camera via R2T, else host screen only when the target is on it). |

### Code map (mission)

- `aizeus_*` (V2 legacy), `aizeus3_*` (runtime/telemetry), `aizeus4` (chat), `aizeus5_*` (importer, effects, forces,
  context).
- `aizeus6`–`aizeus11.sqf`: one per version.
- V012:
  - `aizeus12.sqf`: puppets, poses, buildSet, overrides.
  - `aizeus12_eyes.sqf`: journal, sitreps, scanArea, placeFor.
  - `aizeus12_cmd.sqf`: plays, known, groupsBrief.
- V013:
  - `aizeus13.sqf`: clear ground, buildSet wrapper, scatter, teleport/nearbyHelp overrides, vehState, travel/aheadRoad,
    stranded car/herd/wreck/flat tyre, cover/takeCover/dig-in, playTick override.
  - `aizeus13_life.sqf`: town life and sounds.
- V015: `aizeus15.sqf`: object meanings, standing spots (building positions + ray-probed tops), scene manifest,
  whole-footprint test (`AIZ15_fnc_footBlocked`), compPlace V15 (replaces AIZ14_fnc_compPlace), guard posting, `toSpot`,
  post-spawn unit check loop (spot / under-floor / faction swap), area map + compound flood fill, placeVeh / replaceVeh /
  vehClear, findNear, factionConvert, R2T camera rig.
- V018: `aizeus18.sqf` (read-only helpers: keySeq, keysSince, landmarks, markers, entities, roster); `aizeus5_forces.sqf` boarding wait extended while passengers walk.
- V016: `aizeus16.sqf`: camera panel (`AIZ16_fnc_camShow` / `camHide` / `keyInfo`), loaded by `aizeus16_init.sqf`.
- V014: `aizeus14.sqf`: blocker grid, building facts, siteScan, compPlace/compRepair, screenObjs, factions, passive,
  course, unstick, findClass override (vehicles skip men).
- `init.sqf` loads everything in order; `aizeus12_init.sqf` … `aizeus15_init.sqf` are last.
  `initPlayerLocal.sqf` hooks chat.
- `sounds/README.txt` lists the optional `.ogg` files (prayer call, bells, and the V013 town sounds).

### Chat routing in game

- Side or group chat goes to HQ; global chat goes to Zeus; direct chat goes to the nearest person (enemy soldiers can
  answer).
- `*action*` is ruled by code when it is physical.
- `@zeus <order>` goes to the Director, which can't bypass the rulebook.
- Quick requests (a car, a crate, a medic, "bring my heli", "clear the map") go through code in about a second.
  **During an operation, away from HQ, they are restricted** (V013).
- Console orders and the admins in `config.json` are **god mode**: carried out literally and allowed to repeat.

### Console commands

`/status /orders /op /tasks /plan /features /skills /auto /wishlist /ambience /eyes /journal /plays /twists [off|low|normal|high] /life [town level mood] /quick /trace /quit`
V014: `/sites [purpose] /comps <words> /record /look [question] /factions /pacing /actions`
V015: `/scene [key] /area [place] /r2t [place]`
V016: `/cam [place|key] /campolicy`
V018: `/op [status|approve|go|cancel|list|load <file>|jobs|messages|requests]`

### Config sections (config.json)

- **Core:** `models` (default `deepseek-flash`; director thinking on), `features` (all on except `tactics`), `admins`,
  `governor`, `limits`, `ambience`, `map_draw`, `map_culture` (Altis = Greek Orthodox).
- **V012:** `eyes`, `placement` (`hq_exclusion_m` **600** since V013), `commander`, `twists` (+ `travel_gap_min`,
  `travel_min_s`, `flat_tire`), `puppet`.
- **V013:** `quick` (in-op rules per request kind), `life` (`default_level` low, `auto_radius_m` 2500).
- **V015:** `vision.r2t` (auto | off), `features.ground`.
- **V018:** `operations` (confirm_premise, auto_launch, prefer_rhs, admins, budgets...), `tools.legacy`, `vision.cam.size_px_build`.
- **V016:** `vision.cam` (mode, size_px 280, hold_s, build/play/asked per hour, play_gap_s 90, far_m 300).
- **V014:** `models.vision`, `compositions.dirs`, `sites`, `vision`, `claims`, `pacing`, `actions`, `officer_rounds` 8,
  `twists.travel_every_min` 15.
- **Cost rules:** above $0.02 per order the Director is told "OVER BUDGET"; above $0.045 the order is dropped to
  `wishlist.json`.
- **Price (deepseek-flash):** $0.30 / M input, $0.006 / M cached input, $1.20 / M output. Playtests cost about
  $0.20–0.25 per hour.

## 7. Version history

| Built | Version | What changed | Why |
| --- | --- | --- | --- |
| 9 Nov 2026 | **V020** | Hotfix: required=None crash in PLANNING; repeated step errors fail the op loudly | V019 run (00:25) |
| 9 Nov 2026 | **V019** | Fixes from the V018 session: mandatory = map landmarks only; per-op model-call limit; status never a request / never empty; retry or change after failure via the controller; outbox not blocked by duplicate guards | V018 session |
| 9 Nov 2026 | **V018** | Operation controller: durable request queue (chat / console / consult / design_operation), premise + approval, landmark + character binding, idempotent jobs with reconcile, verification before READY, briefing from bindings, verified markers, outbox with receipts, claim guard, objective predicates + fallback, uid roster, transport reuse + honest pickup + longer boarding wait, camera PASS/FAIL/UNKNOWN with cache, beat gate, campaign outcomes + playbooks, Director tool bundles | V016 playtest + user's V018 architecture proposal |
| 8 Nov 2026 | **V017** | Friendly Zeus; replies always delivered (after ask_director, final answer round); budget talk hidden from players; keys / area ids / grids as locations; 2 looks per request; camera fov 0.55 | V016 playtest |
| 8 Nov 2026 | **V016** | AI camera by cropping a small framed PiP box out of a screenshot; build vs play usage rules; placements verified by the camera (CAMERA CHECK); look for chat roles only when a player asks | R2T read-back failed; user wants verified placements without distraction |
| 8 Nov 2026 | **V015** | Ground awareness: scene manifests (structures by meaning, side, floors, ray-probed tops), guards posted like a human Zeus (guns, tower tops, bunker top floors) after the scene settles, post-spawn unit check (back on spot, out from under floors, wrong faction swapped), whole-footprint scene placement (no clipping, size by request, smaller fallback), compound-scale area map (walls, sheds, gates, enclosure + free floor), place_vehicle inside / under / along / exact, replace_vehicle, vehicle clip check, honest lookup (world search before "doesn't exist"), faction convert + vanilla guard, vision needs a target (R2T rig, gated screenshots), design_operation crash fix | V014 playtest |
| 7 Nov 2026 | **V014** | 2,461 ZEC/ALiVE compositions + Eden/Workshop `.sqe` import, `build_scene` (fit, verify, repair, guards); site database (measured places, `site:X..`); screenshot inspection via mss/Pillow + DeepSeek Flash images (no camera change); operation record + promise check on it; NPC claims made real; action lifecycle (verify, ACTIONS FAILED); pacing (quiet = hold); ops history + creative dimensions in the designer; mod factions (`set_faction`); passive/parley enemies; kart course; measured building facts; join ≠ death; live objectives; officer rounds 8; vehicle look-up skips men; puppets unstick | V013 playtest + "human Zeus" review |
| 3 Nov 2026 | **V013** | Sets on clear ground + scattered props; town life (walkers, market, cafe, beggar, mechanic, workers, police, parked cars, animals, sounds, panic, casualties remembered); twists on the way; quick requests limited mid-op; promise check; negation-aware truth gate; one story person; set pieces only as sets; hostages only via hostage_situation; civilian spawns with names; vehicle state in lookup; text-only chat replies delivered; enemies use cover (dig-in, bound cover-to-cover); teleport moves people; no civilian medics; clean-up keeps story dressing; god-mode repeats; objectives always marked; `group_cleared`; ride checked at dropoff; HQ exclusion 600 m; armed little bird | Both V012 playtests + user wishes |
| 3 Nov 2026 | **V012** | Eyes (sitreps, combat journal, map knowledge, place_for, truth gate), puppet controller, commander plays, sets with posed people / manned guns, named people at spawn, op types + arc + content check, twist deck, clean memory, helicopters really land, field helipads | V011 playtest |
| 29 Oct 2026 | **V011** | Location tools, decoration v3 presets, map drawing, attach anything, fuzzy enemy counts, Greek culture, surrender by talking, no-RHS mission | V010 playtest |
| 27 Oct 2026 | **V010** | Stateless DLL (no mod), chat from every player, rescue flow, action rulebook, shortcut, tactics officer (LAMBS), 14 skills | Alt-tab fix, consistency, speed |
| 25 Oct 2026 | **V009b** | First DLL bridge | Replies only after alt-tab |
| ~23 Oct 2026 | **V009** | Buildings, ambience officer, hostages/intel/hold actions, cost rules, wishlist, background mode | V008 |
| after 18 Oct | **V008** | SQLite registry, general tools, god mode, model router, comms batching | V007 |
| | **V007** | Duplicate guard, nearby help, encounters, markers, quiet radio | V006 |
| | **V006** | Task board, verifier, officers, governor, designer, HQ persona | V5 |
| | **V5** | Fast importer, roles | Speed |
| | **V1–V4** | Basic Zeus, file bridge, skills DSL, chat (V1 Claude, then DeepSeek) | First loop |

## 8. Playtests (notes in the project under `claude/`)

| Playtest | Worked | Problems | Led to |
| --- | --- | --- | --- |
| V018 (8-9 Nov, 16 min, solo, RHS): `playtest_V018_2026-11-09.md` | Request -> ack -> idea -> approval worked | Every op failed: 'bakery' as mandatory landmark, session-wide model-call limit, status question made a new op, empty status, consult approved an unbuilt bakery, outbox dropped as duplicate | V019 |
| V016 (8 Nov, 53 min, solo, RHS): `playtest_V016_2026-11-08.md` | Camera works (CAMERA CHECK caught a bad move); op deployed; NPC defector | Zeus rude; replies lost after ask_director / out of rounds; `V2` / `A4` not locations; chat op request stalled 20 min; story landmarks not matching the ground (church 250 m off, baker / Marek never made); marker skipped but claimed; pickup LZ 330 m away | V017 (+ V018 ideas) |
| V014 (8 Nov, 55 min, RHS): `playtest_V014_2026-11-08.md` | Bridge stable; set_faction; checkpoint scene; Telos fight; crash-site twist | design_operation TypeError (no brief); bunker system clipping through Telos; scene contents unknown (water tower "doesn't exist", guards on the ground / under barracks); factions missed by snipers / shortcut / HQ units, then set to vanilla by mistake; vision 10 looks wasted on the host's view; Black Hawk never got inside the compound; swapped trucks in random spots, into walls; "under the shed" / "along the sandbag wall" not understood | V015 |
| V013 (4 Nov): `playtest_V013_2026-11-04.md` | Town life, NPC talk, kart course in the end | Join counted as death; "big white house" from class name; promise check blocked planned hostage; invented pickup; posed worker NOT MOVING; RHS faction failed; officer wasted rounds on find_class; QRF badly placed; large op slow and silent; objective went "gone"; "Hunter" spawned a man; bridge flapping | V014 |
| V012 #2 (3 Nov, 45 min, RHS): `playtest_V012_2026-11-03b.md` | No crash; puppets followed/boarded; heli landed; field helipad; journal; bearings; Zeus good under trolling / prompt injection | Captive camp built inside a ruined house; captives promised but never made; roadblock = squad in Gravia; 1200 m HQ rule starved the op; "mortar pit" = 2 riflemen; enemies in the open; truth gate false alarms (C14); wrong BDA; two hostages (Angelos/Dimitris); teleport moved the Ghost Hawk; hostage as medic; clean-up removed the camp; dup guard blocked god-mode bolts | V013 |
| V012 #1 (3 Nov, 20 min, RHS): `playtest_V012_2026-11-03.md` | Eyes passed the players' test; journal detailed | Text answers never sent; shortcut 2nd helicopter; touch-and-go landing; wrong direction; tasks verified by wrong ride; cleared group = failure; empty briefing promises; made-up "window"; Arma crash in xaudio2_9 (probably not our code) | V013 |
| V011 (2 Nov, 74 min): `playtest_V011_2026-11-02.md` | DLL solid; assault, intel chain, rescue | Building search error; invented enemies; empty vehicles as enemies; AA by HQ; empty checkpoint; Yannis/Petros; intel in the street; hover called landed; crash (tbb4malloc) | V012 |
| V010 (28 Oct, 85 min) | No alt-tab problem | allowGetIn crash; plain-civilian hostage op; premature "clear"; slow heli move | V011 |
| V008 | **6/10** | Weak locations/immersion | V009 |
| V006 | 5/10 | Duplicate medic, overloading | V007 |

**Known harmless noise:**
- The RHS "HitEngine" script error comes from an RHS model, not our code.
- About 50 "not found" warnings appear at start.

## 9. Check first in the V015 playtest

- [ ] Console: `mission: V015 loaded: ...`; no script errors from `aizeus15.sqf`.
- [ ] Build a checkpoint / outpost: the answer has an `INSIDE:` list (water tower, bunker floors...). Marksmen stand on
  tower tops, bunker guards on the top floor, nobody under a floor. `/scene C..` shows it.
- [ ] "Put the snipers on the water tower" -> move_to_spot; they stay up there (log: no `unit check: ... did not hold`).
- [ ] A big scene asked for inside a town: it fits clear, a smaller one is used, or DOES_NOT_FIT - never through houses.
- [ ] "Park the Black Hawk inside our compound" / "trucks under the shed" / "along the sandbag wall": `area_map` then
  `place_vehicle`; it is really there, or Zeus says it doesn't fit.
- [ ] "Swap the parked vehicles for RHS": `replace_vehicle` per vehicle, same spots and headings, old ones gone.
- [ ] Ask "where is the water tower?" about something from a scene: Zeus finds it, never argues it doesn't exist.
- [ ] RHS faction set: snipers, quick cars / support and new squads come in RHS (`unit check: faction ... ->`).
- [ ] (The R2T `/r2t` check is obsolete - V016 uses `/cam HQ` instead; see `claude/V016_build.md`.)

## 10. Open risks / not verified in Arma

- **V015 footprint cost:** up to ~10 poses x every major object x ~37 rays in a scheduled script; a 100-object scene may
  take several seconds (timeout 60 s). Bushes are ignored, trees block.
- **V015 standing spots:** tops are probed on objects taller than 3.5 m; some towers (ladder-only) may have platforms the
  AI cannot reach on foot - men are placed there directly and kept by the spot check, but won't climb down on their own.
- **V015 faction swap:** right after spawn only, skips named / keyed / captive units; a swapped sniper loses the V010
  relocation loop.
- **V015 enclosure:** walls are grown by one 2.5 m cell to close entrances; a compound with a wide-open side reads as
  "no closed compound" (place_vehicle 'near' / 'along' still work).

- **V014 vision:** DeepSeek Flash image input is assumed (V4.1 Flash, Sep 2026). If the API rejects images (400) vision
  turns itself off; set `models.vision` to another image model or `vision.enabled` false.
- **V014 compositions:** ZEC scenes use vanilla classes; a few may be missing on some maps and are skipped. Placement
  of big scenes (35+ objects) in dense towns can fail with DOES_NOT_FIT - the tool tries 3 scenes x 3 spots.
- **V014 site scan cost:** a 450 m scan runs in a spawned SQF thread (~1-3 s); background scans every 2 min near players.

- **Classes:** police uniforms and cars need Apex; without them police look like civilians. Prop and goods class lists
  are filtered with `isClass` at runtime, so missing ones are skipped silently.
- **Sounds:** vanilla sound files are found by keyword through `addonFiles`; it's unknown what they match. Adding
  `.ogg` files to the mission's `sounds\` (see its README) is the reliable path.
- **Performance:** the clear-ground search in dense towns (it pre-filters blockers per candidate), and town life
  spawning in a busy town.
- **Dig-in:** it applies to any idle hostile group that becomes aware (knowsAbout ≥ 0.7, COMBAT, or a player within
  250 m), and frees posed guards when it triggers.
- **Promise check false positives:** if HQ keeps getting refused for something real, the claim's keywords in
  `zeus13/truth13.py` `CLAIMS` need to match the registry description.
- **Quick-request in-op detection:** an op counts as running when `memory.operation` is set or the task board has an
  active task. "At HQ" means within 600 m of `state.base`.

## 11. SQF and code pitfalls learned (save time)

- **`forEach [..] select {..}`** parses as `(forEach ..) select ..`. Always parenthesise: `forEach ([..] select {..})`.
- **`_forEachIndex`** doesn't exist inside `select {}` / `apply {}`. Use a `forEach` with an `if`.
- **`exitWith`** inside nested `if ... then {}` blocks in a loop: avoid it; restructure with `if`.
- **`params` on `call`** unpacks array arguments. Pass `[[...]]` when a function takes one array.
- **Keys:** `AIZ5_fnc_obj` returns a **Group** for `P` keys and units for `N` keys. An empty vehicle's `side` is
  sideUnknown. `side unit` turns ENEMY after team-kills, so use the group side / `AIZ12_fnc_sideOfPlayer`.
- **`DIRECTOR_SYS` is `.format()`ed:** literal braces must be `{{ }}` (a V013 test checks this).
- **Overriding a mission function:** save the old one (`AIZ13_fnc_xV12 = AIZ12_fnc_x;`), then redefine. Loops that
  call functions by name pick up the override.
- **Passing extra SQF arguments from a Python mixin:** use a thread-local flag and a regex on the expression in `_q`
  (see `Tools13._q` for `buildSet`, `Tools12._q` for names).
- **Device shell:**
  - `tar` on OneDrive files can fail with "file changed"; copy instead.
  - Without delete permission, `mv` and `rm` fail in connected folders.

## 12. Ideas noted, not built

- Persistent player profiles and reputation (play style, skill, history).
- Speech-to-text.
- More tools from `wishlist.json` after each playtest.
- Reverting town moods after an operation ends.
- Market buyers walking between stalls.

## 13. Project docs (Claude project "Ai_zeus")

| Doc | Content |
| --- | --- |
| `claude/project_context.md` | Older summary (as of V011). This handover supersedes it. |
| `claude/V012_proposals.md` | The V012 design proposals (eyes, direct control, ops, twists...). |
| `claude/V018_build.md`, `claude/V018_progress.md` | V018 architecture, migration, tests, acceptance checklist, requirement matrix; the work log. |
| `claude/tools_and_structure_V017.md` | All tools by role and job, the op pipeline, the code map, overlaps. |
| `claude/V012_build.md` … `claude/V016_build.md` | What each build contains and what to check. |
| `claude/playtest_V011_2026-11-02.md`, `claude/playtest_V012_2026-11-03.md`, `claude/playtest_V012_2026-11-03b.md`, `claude/playtest_V013_2026-11-04.md`, `claude/playtest_V014_2026-11-08.md` | Playtest analyses. |
| `claude/handover_r2t.md` | The V015 R2T read-back investigation (stopped; superseded by the V016 crop). |
| `handover.md` | This file (project copy). |
| `AI_Zeus_HANDOVER.md`, `Another text` | Old V009b handover (duplicates of each other); superseded. |
