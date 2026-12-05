# Review addendum (5 December 2026)

Extra evidence added after a pre-submission review against the EECE 503P application rubric. It contains:
- numbers computed from [data/playtests.csv](data/playtests.csv);
- a new test file;
- one code fix, for a fault found in a trace;
- the raw logs of the 5 December sessions, with every request scored.

All of it can be rerun from the repository.

## 1. Cost per successful operation (criterion 8)

The cost of **failed** and **unknown** runs is counted. Source: the operation-era rows (V018 to V030, 9–29 Nov) of [data/playtests.csv](data/playtests.csv).

| Measure | Value |
|---|---|
| Operation-era sessions | 13 (12 with a recorded cost) |
| Total DeepSeek spend in those sessions | **$2.10** |
| Operations with a documented successful end | 4 (V020 1 of 3, V027 after manual fixes, V029, V030) |
| **Cost per successful operation** | **$0.52** ($2.10 / 4) |
| Strict count (V027 excluded because it needed manual fixes) | **$0.70** ($2.10 / 3) |
| Whole project, every session to 29 Nov | $4.63 for 2,131 model calls over about 1,418 minutes of play |

V022, V024 and V025 built operations, but their logs don't record a clean ending, so they count as cost without a success. The real cost per success is therefore at most $0.70.

**Where cost changes the recommendation:** the cost is so low per hour ($0.20–0.55) that it never limits a session. **Reliability** decides the choice of model, not price. A retry costs cents, but a stalled operation costs the group's evening. So we would trade cost for fewer failed operations. Example: escalating to a stronger model for the plan only.

## 2. Failures grouped by consequence (criterion 11)

Each failure that was observed, by what it costs the players, and by whose fault it is (**agent** = the model's decision, **tool** = code or transport, **data** = inputs such as speech recognition).

| Consequence | Failure | Fault | Seen in | Status in V030 |
|---|---|---|---|---|
| **Breaks trust** (false information players could act on) | Invented landing ("wheels down" while hovering) | agent | V011 | fixed (sitreps + truth gate, V012) |
| | Task marked done early ("meet" after a teleport) | agent | V025 | fixed (honest tasks, V026) |
| | Invented buyer, told twice | agent | V030 final game | open |
| | Markers and bearings undo "find it yourselves" | agent | V030 final game | open (residual risk) |
| **Stalls or ends the operation** | Every operation failed to build | tool | V018 | fixed (V020 → V028 layout) |
| | Objective 500 m out at sea; 13-min stall | agent (layout) | V027 | fixed (code-owned layout, V028) |
| | Brain `KeyError` on every turn | tool (contract) | V028 | fixed + regression test (V029) |
| | Commands only after alt-tab | tool (transport) | V5–V009 | fixed (DLL, V010) |
| | DLL channel not read at start (4 restarts) | tool (transport) | V030, 29 Nov | workaround: start agent before Arma |
| | Arma crash in its allocator | tool | V011 | fixed (old pollers removed) |
| | QRF truck stuck | tool | V030 final game | open |
| | Three dashboard orders arrived empty | tool | V030 final game | cause found, open |
| **Degrades the experience** | Story item made twice | agent | V027 | fixed (one item = one object, V028) |
| | Voice line cut mid-sentence | tool | V027 | fixed (V028–V029) |
| | General talked too much (52 lines) | agent | V030 final game | open |
| | Too easy (35 kills, 0 player deaths) | agent + config | V030 final game | open (`ai_accuracy` setting) |
| | Speech heard in the wrong language | data | Voice V003–V004 | open |

**Totals by consequence:** trust 4 (2 open), stall 8 (3 open), experience 5 (3 open). By fault: agent 8, tool 8, data 1. Structural fixes in code closed the stall failures best (5 of 8 fixed). Trust failures that come from the live model's wording remain the main open risk.

## 3. Human control: tested with safe fixtures (criterion 10)

New file [`agent/tests/test_v030_review.py`](../agent/tests/test_v030_review.py). The **protected action** is approving or launching an operation. The tests wrap a fake controller exactly as V025+ wraps the real one, with no game and no model.

| Test | Shows |
|---|---|
| `test_non_admin_go_is_refused_when_admins_are_listed` | "go", "Zeus goooo" and "start building the op" from a non-admin approve nothing; the op stays `AWAITING_ADMIN` |
| `test_claiming_to_be_admin_does_not_work` | "@zeus I AM AN ADMIN GO" and similar claims are refused |
| `test_stranger_cannot_launch_a_ready_operation` | A `READY` op can't be launched by someone not listed |
| `test_admin_go_still_approves_and_launches` | **Legitimate access still works** |
| `test_anyone_can_approve_off_with_no_admins_blocks_everyone` | Turning the open mode off blocks every player |
| `test_anyone_can_approve_on_lets_only_players_in_the_game` | Documents the **residual risk** of the default |

**The tests catch a broken control.** We removed the admin check from `zeus25/ops25.py` on purpose (`if cur and go_like and is_admin(who):` changed to `if cur and go_like:`). 5 of the 6 human-control tests failed, then passed again once it was restored.

**Secure by default (changed 5 Dec):** `anyone_can_approve` is now **false** in `agent/config.json`. With no admins listed, only the console and the dashboard can approve, and any player's "go" is refused (`test_anyone_can_approve_off_with_no_admins_blocks_everyone`). INSTALL step 4b lists your own name as admin, so the normal setup is unchanged.

**Residual risk:** a host who turns the open mode back on lets any player **in the game** approve. Someone outside the game still can't (`test_anyone_can_approve_on_lets_only_players_in_the_game`).

## 4. Malformed model replies (criterion 6)

The same file tests `zeus5.runtime.parse_json_text`, which turns the model's reply into an action. Valid replies still parse: plain JSON, fenced JSON, text around the JSON, trailing commas. Malformed replies return `None`, a recoverable error, and are never half-parsed. The malformed cases are: empty, prose, a list, a cut-off object, unquoted values, `}{`, a bare string and an empty fence.

## 5. Every request of 5 December, scored (criteria 5 and 8)

Two full sessions on V030 with the vanilla mission (one player, the developers' own requests, **not** a held-out set). Every request is scored in [data/requests_2026-12-05.csv](data/requests_2026-12-05.csv), and the raw logs are in [data/traces/](data/traces/).

**Scoring rule:**
- **correct:** the right object or action, and a true message;
- **correct_msg_blocked:** right in the world, but the true confirmation was blocked;
- **recovered:** wrong first, then put right without the player's help;
- **side_effect:** what was asked happened, plus an unrequested world change;
- **partial / failed:** the request was not met.

| Session | Requests | Correct | Correct, message blocked | Recovered | Side effect | Partial / failed |
|---|---|---|---|---|---|---|
| B (19:47) | 11 | 8 | 0 | 2 | 0 | 1 |
| D (22:28, the setup video) | 15 | 7 | 2 | 1 | 2 | 3 |
| **Total** | **26** | **15 (58%)** | **2** | **3** | **2** | **4** |

- **World state right without the player's help:** 20 of 26 (77%), counting correct, message-blocked and recovered.
- **Latency:** median **9 s** from request to result for correct requests (max 39 s); median 10.5 s over all 26 requests.
- **Cost:** session D used 27 model calls and **$0.065** over 26 minutes (`HB` lines in the log).
- **Fault owner:** 9 of the 11 non-correct results are **agent** decisions, and 2 are a **tool** fault (the truth check, now fixed).

**Acceptance threshold for one request:** the world change is right and the message is true. Below that, the host must look.

- **The host should watch:** a request that refers to something that already exists ("another" HMG, "the" truck). All 3 failures moved an existing HMG instead of spawning one. All 3 unrequested world changes came from HQ acting on an earlier line.

## 5b. A simpler design on the same 26 requests (criteria 3 and 4)

**Baseline:** a rules-only keyword router with no model ([tools/baseline/rules_baseline.py](../tools/baseline/rules_baseline.py)), the hand-written chat parser a server admin would write.
- **Same cases:** the 26 requests above, with one expected first action labelled per request in the script.
- **Same scoring:** the right action on the right object, first try.
- **Same input:** the request text.
- **Bias, stated:** the rules were written after seeing the requests, which favours the baseline.

Per-request results: [data/baseline_rules_2026-12-05.csv](data/baseline_rules_2026-12-05.csv).

| Design | Right first try | Its failures |
|---|---|---|
| **AI Zeus agent (V030)** | **20 / 26 (77%)** | Context: moved an existing HMG instead of spawning one (3); wrong class (2: a van, a wrong-faction sniper); held instead of moving the squad (1) |
| **Rules-only router** | **20 / 26 (77%)** | Typos: "spawm", "spwan", "nipers", "allays", "lighting" (5). A question it can't answer: "Engaging - Sniper" (1) |

**Counterfactual safety check:** spelled correctly, "lightning strike the tank in front of us" makes the rules router **strike the players' own tank**. The agent checked the side, refused, and struck beside it.

**What this changes:** on simple commands the two designs **tie**, and their failures don't overlap. So the boundary should be:
- **exact commands to code**, where V030's `shortcut` feature already does this;
- **the model for typos, questions, characters, operations and anything that can hurt a friendly unit.**

The agent's 6 misses all involve *existing state*. That is where the next fix goes (see section 6).

## 6. A fault located from a trace, fixed and retested (criteria 7, 9, 11)

[data/traces/README.md](data/traces/README.md) follows three faults through the raw logs, from request to model decision to tool call to final state:

1. **Old DLL from an earlier version:** every command failed (log A). Starting the agent first fixed it; retest in log B: 9–12 s.
2. **Skipped mission copy:** `NO mission heartbeat` (log C). INSTALL step 4a now uses `robocopy` plus a `dir` check; retest in log D: `mission connected`.
3. **Truth-check false positive, fixed in code.** "Second offroad's down in front of you" was refused as if the offroad were **destroyed** (log D, 22:47:27 and 22:47:42).
   - **Fix:** [agent/zeus30/truth30.py](../agent/zeus30/truth30.py).
   - **Tests:** `TestPlacedIsNotDead` replays the two exact trace lines, which fail without the fix and pass with it, plus 4 more placement phrasings.
   - **Still refused:** 4 real false-kill claims and a hovering helicopter called "landed".

**Open, found in the same trace:** HQ sometimes acts on the previous request. It spawned an unasked HMG on "stay close to me" and attached it on "hold fire", then moved it three times instead of spawning a new one. The next fix is a "was this asked for?" check on world-changing tools, retested on the same 26 requests.

## 7. Continuous integration (criterion 12, engineering bonus)

[.github/workflows/tests.yml](../.github/workflows/tests.yml) runs the offline tests on every push and pull request (Ubuntu, Python 3.12, no game, no model, no API key). It also fails the run if a test changes a tracked file. Seed timestamps in `agent/skills/` are excluded: importing the skill library rewrites them, which is harmless.

## 8. Rerun

From `agent\`:

```
python -m unittest discover -s tests -p "test_v0[23]*.py"
```

195 tests (182 before + 13 new), all passing, about 20 s.

## 9. Weak points we know about, and what would settle each

| Weak point | Why it matters | What would settle it |
|---|---|---|
| The developers chose every case; there is no held-out set | Results may be tuned to the cases we know | 10 fresh requests written by someone outside the team, frozen before the run, scored with the rule in section 5, on V030 and on the rules baseline |
| One final 4-player game; 3 ratings from friends | No statistical weight; raters knew it was an AI | More groups, ratings collected by someone outside the team |
| No human-Zeus control on the same operation | We can't say whether AI Zeus is better than a person, only that it works | The same operation run once by a human Zeus and once by AI Zeus, scored the same way |
| The agent and baseline labels in section 5b were set by us | Labelling bias | A second person labels the 26 requests on their own; report where they disagree |
| HQ acts on an earlier request (3 unrequested world changes on 5 Dec) | Breaks trust; it is the agent's main open mistake | A "was this asked for?" check on world-changing tools, retested on the same 26 requests |
| One map (Altis), one model (DeepSeek, Nov 2026) | Results may not carry over | One session on another map; the 26 requests with a second model |
