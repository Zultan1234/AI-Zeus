# AI Zeus V018: operation controller - architecture, migration, tests, checklist

Built 9 Nov 2026 from V017, following `AI_Zeus_V018_Architecture_Proposal.md`. **Offline-tested only; nothing here has
been observed inside Arma yet.** Agent `Agent_V018`, missions `AI_ZEUS_TEST_ALTIS_V018.Altis` (RHS) and
`AI_ZEUS_TEST_ALTIS_NORHS_V018.Altis` (vanilla `mission.sqm`). The runtime provider is still DeepSeek.

## 1. What changed in one paragraph
Operations used to be a single model call plus whatever the Director remembered. Now one service, the
**OperationController**, owns each operation from request to debrief. It stores everything in SQLite
(`ops_v018.db`), asks an approver before building, ties every place and person to the real map, builds each part as an
idempotent job, checks the result in the game, and only then sends a briefing generated from what was checked.
Chat, console, `@zeus` and the Director's `design_operation` all feed the same queue.

## 2. Components (who owns what)
| Service | File | Owns | Model use |
| --- | --- | --- | --- |
| OpStore | `zeus18/store.py` | requests, operations + transitions, objectives (prereqs, typed predicates, fallbacks), elements (role, spec, game keys, build / verify state), jobs (idempotency key, attempts, key counter before, receipt), facts (source: authored / planned / observed / visual / belief / claim, invalidation), messages (outbox), players (uid roster), inspections (camera evidence cache), outcomes, notes (FTS5 or LIKE) | none |
| OperationController | `zeus18/controller.py` | lifecycle DRAFT -> AWAITING_ADMIN -> PLANNING -> BUILDING -> VERIFYING -> READY -> ACTIVE -> DEBRIEF -> ARCHIVED (+ REPAIRING, FAILED, CANCELLED); approvals; binding; jobs; verification; markers; briefing; objective predicates; fallbacks; insertion; roster refresh; beat eligibility | premise (1 + 1 per change), designer (1, + 1 replan if a mandatory landmark is missing) |
| Binding | `zeus18/binding.py` | landmark words vs the real map; names that the players are told to meet | none |
| Premise | `zeus18/premise.py` | idea prompt, validation, operation files, request / approve / cancel / change words | - |
| Outbox + ClaimGuard | `zeus18/comms.py` | persisted messages with delivery receipts (3 tries); refusal of "marked on your map" / "landed" / "op ready" without evidence; one-reference directions | none |
| Inspector | `zeus18/vision18.py` | camera question framed on all targets, PASS / FAIL / UNKNOWN, one reframe, cache by geometry version | vision call (existing) |
| Bundles | `zeus18/bundles.py` | Director tool subsets; legacy tools hidden | - |
| Tools18 | `zeus18/tools18.py` | thin routing only: design_operation / request_operation / operation_status -> controller; radio / gm_say -> ClaimGuard; transport reuse + honest pickup; camera check -> Inspector; `plan_operation` (designer without deploying) | - |
| Mission helpers | `aizeus18.sqf` | read-only queries: key counter, keys since, landmarks, markers, entities, roster | - |
| Mission change | `aizeus5_forces.sqf` (V018 copy) | boarding clock extended while passengers walk to the aircraft (max 12 min); "waiting" notes; no "boarded" event for 0 passengers | - |

Reused unchanged: bridge DLL, chat routing, registry, scene manifests (Ground), site DB, PhaseRunner14 element code
(called one element at a time), the V016 crop camera and CamPolicy, the twist deck, task officers, verifier.

## 3. How a request flows
1. "make us an op" (any chat) -> `ChatAgent.fast_path` -> `controller.handle_chat` -> request row + acknowledgement
   message saved -> outbox delivers it (receipt). No model involved. The same happens from the console
   (`push_directive`), from a consult (`ask_director` text that is an op request) and from `design_operation`.
2. DRAFT: discovery (towns within 3.5 km of HQ, loaded factions, roster, vehicles at HQ, past outcomes, 2 GM playbooks
   by FTS) -> premise JSON -> validated (`clean_premise`) -> faction policy (prefer RHS when loaded; a missing RHS faction
   is SAID, not silently replaced).
3. AWAITING_ADMIN: Zeus shows the idea. Approver says go / yes (chat or console), or a change ("make it at night") ->
   premise rewritten, revision + 1. Reminder after 3 min, expires after 30 min.
4. PLANNING: designer call -> `bind()`: landmark words moved onto the real building (AIZ18_fnc_landmarks); unbound
   landmark words removed from the player text; a MANDATORY landmark that does not exist -> one replan with "there is
   no X", then FAILED with the reason. Premise characters are given to the hostage / an informant group, or added as a
   real person; names the players are told to meet that exist nowhere are removed from the briefing. Objectives get
   typed predicates (hostage_rescued, entity_near HQ after rescue, intel_found, objective_captured, players_near).
   Plan-level content check adds a tracked set to empty objectives.
5. BUILDING: one job per element, critical first. Idempotency key `op:revision:element:version`. The mission's key
   counter is read before each job; an unclear answer ("mission busy - no answer in time") leaves the job `sent`, and
   the next tick looks for keys made since then near the element before ANY retry (`reconciled`). Max 2 attempts.
6. VERIFYING: objective in the game near its bound place (fresh query), hostage alive with the right name (rename via
   brief_npc; if the game keeps another name, the story adopts the game's name - never a second person), informant
   exists by name, scene registered, stronghold / intel exist. Failures -> one repair round -> else FAILED with reason.
   Objective markers drawn as mandatory (never skipped; moved 30-180 m if crowded) and read back (AIZ18_fnc_markers).
   One camera check of the main scene (setup budget) - FAIL is recorded for the Director, UNKNOWN is not a failure.
7. READY: briefing from the stored bindings (one reference point: HQ), "marked on your map" only if verified.
   `auto_launch` -> ACTIVE.
8. ACTIVE: deferred phases build when their trigger fires (players_near / after_minutes / after_objective), so a route
   change simply means they wait. Plan twists wait for eligibility (not at HQ, not in a fight, not during a pickup) and
   expire quietly after 25 min. Objective predicates are evaluated every tick from typed mission events. If the
   informant is killed, documents are placed as a fallback and HQ says so. All main objectives done / failed -> DEBRIEF
   -> outcome saved (campaign memory) -> ARCHIVED. Queued requests start next.

## 4. Configuration (config.json)
- `operations`: confirm_premise (true), auto_launch (true), prefer_rhs (true), admins ([] - the host and the console
  always can approve), max_setup_model_calls 5, max_job_attempts 2, approval_reminder_s 180, approval_expire_s 1800,
  landmark_radius_m 1500, bind_max_m 900, walk_max_m 150, max_area_km 3.5, files_dir "operations", db "ops_v018.db",
  campaign_id "default"; optional beat_min_from_hq_m 600, beat_expire_min 25.
- `tools.legacy` (false): true gives the Director the old ~100 tools.
- `vision.cam.size_px_build` 360 (setup), `size_px` 280 (play).
- Budgets are separate: setup model calls (operations.max_setup_model_calls), setup/live/asked camera looks
  (vision.cam.build_per_hour / play_per_hour / asked_per_hour), repair (max_job_attempts + one repair round). The V009
  $0.02 / $0.045 per-order rule no longer applies to operations (they are not Director orders any more).

## 5. Migration notes
- New files only, plus small edits in the V018 copies of `zeus_v018.py` (wiring), `zeus11/mapdraw.py` (mandatory
  markers moved, not skipped), `zeus16/camera16.py` (picture size by phase) and `aizeus5_forces.sqf` (boarding wait).
- `ops_v018.db` is created on first start. Delete it to forget all operations. `op_record.json` (V014) is still
  written for the other roles (PromiseGuard14), now from the bound plan.
- Mixins: Tools18 only routes; the behaviour sits in services. The older Tools12-17 chain is unchanged.
- Rollback: run `Agent_V017` with the V017 mission; nothing in V017 was touched.

## 6. Tests
- **Offline:** 434 pass, 4 skipped (`run_tests.bat`). 44 are new in `tests/test_v018.py`, on a fake game
  (`tests/fake18.py`) and on the real Tools class with the V016 fake mission. Plus an offline smoke run of the
  controller with the REAL Tools + PhaseRunner14 on the fake mission (found and fixed: the 5 s objective cache, and the
  duplicate guard answering "identical call already done" to a repair).
- `aizeus18.sqf` / `aizeus18_init.sqf`: sqflint 0 errors; the `aizeus5_forces.sqf` change adds no lint findings.
- **In Arma: nothing yet.** Every claim above is from mocked runs.

Regression scenarios covered (all mocked): op requested in chat accepted and run to ARCHIVED; consult hand-off
(V016 20-min stall); reply after tool-budget exhaustion; church briefing on houses; flexible landmark dropped;
mandatory landmark missing -> honest failure; characters created / ghost "Marek" removed; failed rename -> real name
adopted, one person; marker claims refused when unverified; mandatory marker moved not skipped; water tower found
from the manifest; parking FAIL must be fixed, both vehicles framed; camera UNKNOWN never absence (one reframe);
inspection cache; duplicate spawn after timeout reconciled; restart mid-build resumes without a second spawn; player
reconnect keeps uid; route change -> deferred phase waits; beats not at HQ / before ACTIVE; informant dies -> documents
fallback; RHS requested but not loaded -> said, not substituted; READY refused when a part claims success but is absent;
duplicate helicopter -> the returned aircraft is reused; operation file builds without a model call; admin change
request vs banter; non-admin cannot approve; cancel + queue; tool bundles small, legacy hidden.

## 7. In-game acceptance checklist (V018)
- [ ] Console: `mission: V018 loaded: operation controller helpers`; no script errors from `aizeus18.sqf`.
- [ ] Chat "make us an op": an answer within ~2 s; then the idea; `/op requests` lists it.
- [ ] Say "make it smaller" -> a revised idea. Say "go" -> "Approved - building it now".
- [ ] `/op jobs` fills with done jobs; no duplicates; the briefing comes only after `/op` shows READY/ACTIVE.
- [ ] Every place in the briefing is really that kind of building; every named person exists and has that name.
- [ ] "Objective is marked on your map" only when the marker is on the map.
- [ ] Stop the agent mid-build, start it again: `V018: resuming operation ...`, it carries on, nothing spawns twice.
- [ ] Heli insertion with the LZ away from you: HQ/pilot tells you distance + direction; the heli waits while you walk;
      ask again after it leaves -> the same helicopter comes back.
- [ ] Free the hostage -> "done"; bring him to HQ -> the operation debriefs; `/op list` shows it ARCHIVED.
- [ ] No travel encounter while you are still at HQ or before the briefing.

## 8. Requirement -> implementation
| # | Requirement | Status |
| --- | --- | --- |
| 1 | Lifecycle, approval, readiness, progress, cancel, recovery | DONE (controller states, `/op`, resume from the db) |
| 1 | Chat + console + consult + design_operation -> one durable queue | DONE |
| 1 | Long setup beyond chat/consult budgets | DONE (controller thread, one job per tick) |
| 1 | Truthful acks + eventual ready/failed messages | DONE (outbox, persisted before delivery) |
| 2 | Extend registry / op records; fiction vs plan vs observed vs visual vs belief vs claim | DONE in OpStore (facts.source); registry + op_record.json kept |
| 2 | Stable IDs, evidence, freshness, relationships, commitments | PARTIAL: ids, evidence, timestamps, invalidation, element-entity links; commitments stay in op_record (V014) |
| 2 | Role-specific context per call | PARTIAL: controller view for Director and chat roles; no token-budgeted assembler |
| 2 | Structured live queries + text retrieval | DONE: SQL + FTS5 (LIKE fallback) for playbooks / outcomes |
| 3 | Operation file, else premise + admin confirmation | DONE |
| 3 | Discover players, capabilities, factions, assets, sites | DONE (roster, factions, vehicles at HQ, towns; sites via the designer) |
| 3 | Objective dependencies, measurable outcomes, recovery branches | PARTIAL: prereqs + typed predicates + intel fallback; no general branch editor |
| 3 | Bind physical claims before the briefing; verified critical content before READY | DONE |
| 4 | Persistent identity + session roster | DONE (uid, session, caps, connected); willingness/prefs field exists, not asked |
| 4 | Transport: seats/crew/pickup access/extraction | PARTIAL: honest pickup distance, longer wait, aircraft reuse; no seat / fuel planning |
| 4 | Boarding delays, refusal, disconnects, failed transport, no duplicates | PARTIAL: delays + duplicates done; refusal/disconnect handled only by the existing passenger filter |
| 5 | Composition metadata + registered spawned contents | PARTIAL: manifests (V015) used; NO curated 30-50 entry metadata set yet |
| 5 | Relation-based placement, geometry checks | PARTIAL: V015 place_vehicle modes + clip check; camera frames the relation; no new solver |
| 5 | Question-framed camera, PASS/FAIL/UNKNOWN, reframe, repair | DONE (repair is the Director's, told by the CAMERA CHECK line) |
| 5 | Inspect when useful, cache, invalidate on geometry change, crop distraction | DONE |
| 6 | Encounters from progress/route/pacing; not at HQ; not visible; no forcing | PARTIAL: eligibility gate + tracked plan twists with expiry; premise beat ideas only advise the Director |
| 6 | Unexpected choices, meaningful failure | PARTIAL: early rescue counts (no hard gate), failure predicates + debrief |
| 6 | Campaign outcomes + GM playbooks, no extra agents | DONE (outcomes table + 8 playbooks, retrieved into the premise call) |
| 7 | Small tool bundles, legacy routed | DONE (~45 / ~25; legacy hidden; design_operation routed) |
| 7 | Code for routine work, models for judgement | DONE for operations |
| 7 | Resumable jobs, idempotency, reconcile after timeouts | DONE (key counter + position; no engine-side receipt tag) |
| 7 | Separate setup / live / repair budgets | DONE (see section 4) |
| 7 | Explicit services instead of more mixins | PARTIAL: new logic in services; Tools18 is a thin router; V012-V017 mixins remain |

## 9. Known limitations (honest)
- Untested in Arma. In particular: whether Altis churches answer to `nearestTerrainObjects ["CHURCH"]` (there is a
  class-name fallback), and whether `hostage_situation` with building_type "church" picks the church.
- Reconcile adopts any new key near the element made after the job started - a different thing spawned there in the same
  seconds could be mistaken for it.
- Delivery receipts are server-side (the tool succeeded), not "the player's screen showed it". Markers are checked
  with `allMapMarkers` on the server.
- Premise objectives map to plan objectives by order. Officer / HVT characters are background only.
- The briefing is template text (factual by construction), less colourful than the designer's prose.
- The Director can still act on its own during ACTIVE; it is told not to build the controller's parts.
