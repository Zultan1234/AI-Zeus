# AI Zeus V007

An AI game master for Arma 3. V007 is V006 plus the fixes from the first V006 playtest
("sometimes less is better"). It pairs with the mission **AI_ZEUS_TEST_ALTIS_V007**.

## How to run

1. Start Arma 3 (with **-filePatching**) and host **AI_ZEUS_TEST_ALTIS_V007** on Altis.
2. Double-click **start_v007.bat**. The DeepSeek key lives only in this file.
3. Wait for `mission connected`, then type an order, e.g. `Set up an operation on the hill I marked, 20 minutes.`

`run_tests.bat` runs the offline tests. The console text is also saved to `logs\console_<date>.log`.

## What changed from V006 (playtest notes)

| Playtest note | V007 |
|---|---|
| A second medic was sent | The task officer had written checks that could never pass (stage "staging", id "medic"), so the deadline ran out and it retried. Stage names and ids are now checked when written, and the code's own checks (support "done", transport "complete") decide. A finished job is never redone. |
| HQ kept sending friendlies | Duplicate guard: the same kind of request for the same player gets the existing task's status instead of a new task. Command grants only what was asked. The governor allows at most 2 new friendly elements per 10 min and now also counts command's actions. Officers get at most 2 actions per attempt. |
| A truck-borne medic for one wounded player | **nearby_help**: the nearest friendly soldier (a medic or engineer preferred) walks over and heals, repairs or covers. A truck from far away is only sent if nobody is near. |
| Friendly infantry didn't hear direct chat | Anyone within earshot answers on direct chat in character: civilians, friendly soldiers, pilots, crews (enemies only when captive or very close). Friendly soldiers can follow, hold, regroup or patch you up on the spot. People near you also sometimes speak first (rarely, never in a fight). |
| No events on the way | **encounter**: a civilian checkpoint, a broken-down car, refugees or a small patrol on the road ahead, out of sight. Operations add one "On the way" phase on long trips. At most one every 8 min. |
| The AI couldn't see map markers | Your map markers are shown to the Director and usable as locations: `marker:the hill`, `marker:enemy`. |
| HQ talked too much and too excitedly | Radio calls are capped at 30 words, in short radio style (copy, wilco, ETA 3 mikes). Unsolicited calls need 45 s of quiet, and the net stays silent while you're in contact. Max 2 calls per answer. HQ is the one voice (Overlord, callsign pinned), with lower temperature (0.9) and fewer task announcements. |

## Settings (config.json)

- `features`: V006 switches plus `quiet_radio`, `duplicate_guard`, `nearby_help`, `npc_any_ai`, `npc_initiative`, `encounters`, `markers`.
- `radio_max_words` (30), `radio_min_gap_s` (45), `contact_quiet_m` (150), `gm_max_words` (40).
- `npc_chatter_every_min` ([8, 15]): how often someone nearby may speak first.
- `governor.friendly_per_window` / `friendly_window_s`, `governor.encounter_min_gap_s`.
- `duplicate_task_window_s` (300): how long a finished task still counts as "already done".

## Console commands
`/status /orders /op /tasks /plan /features /skills /auto /trace /quit`

## Files
- `zeus_v007.py`: agents, tools, app
- `zeus5\`: runtime (bridge, world incl. markers, memory, model client)
- `zeus6\`: console, task board, verifier, governor, officers, designer, persona (V007 changes inside)
- Mission: `aizeus7.sqf` (nearby help, soldiers' context, encounters, markers) plus `aizeus7_init.sqf`, on top of the V006 files
