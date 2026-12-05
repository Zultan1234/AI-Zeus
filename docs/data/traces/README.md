# Raw traces from 5 December 2026

These are four real agent console logs from the day the setup and demo video was recorded: V030 on the vanilla mission, one player. The only edits: the player's name is replaced by `PlayerA`, the Windows user folder by `<user>`, and the OneDrive organisation by `<org>`. No line was removed. API keys are never printed by the agent (the log shows only the variable name).

| File | Session | What it shows |
|---|---|---|
| [`2026-12-05_A_old_dll_console.log`](2026-12-05_A_old_dll_console.log) | 19:36 | **Failure:** every command times out |
| [`2026-12-05_B_fixed_start_order_console.log`](2026-12-05_B_fixed_start_order_console.log) | 19:47 | **Retest after the fix:** the same requests work in 7–12 s |
| [`2026-12-05_C_mission_not_copied_console.log`](2026-12-05_C_mission_not_copied_console.log) | 21:54 | **Failure:** the mission never starts (install fault) |
| [`2026-12-05_D_setup_video_console.log`](2026-12-05_D_setup_video_console.log) | 22:28 | The recorded session: successes, agent mistakes, and a truth-check false positive |

Every request in sessions B and D is scored in [`../requests_2026-12-05.csv`](../requests_2026-12-05.csv).

---

## Fault 1: an old DLL from an earlier version (A → B)

**Request → decision → tool → final state (log A):**
1. `19:38:37` PlayerA: "spawn me on an offroad truck"
2. `19:39:07` `spawn_vehicle C_Offroad_01_F`, then `-> FAILED: mission did not read the command (not running / paused?)`
3. The same failure repeats for `find_class` and `gm_say`. Zeus guesses that "the game is paused" (wrong) and holds.

**Locating the fault from the trace:**
- `19:36:16 delivery: could not update aizeus_x64.dll - Arma is running`: the agent was started after Arma.
- `19:36:40 extension: old extension 'aizeus 1.0' loaded`: Arma loaded the DLL left by the older v9 companion.
- `19:36:44 first poll (dll false)` and `orders now arrive via the game-folder link`: the agent fell back to the slow file-cache channel.

**Change:** quit Arma, start the agent first, then Arma. INSTALL.md already says this; the setup video now shows it.

**Retest (log B):** `19:47:56 DLL up to date`, `19:52:06 first poll (dll true)`, `orders now arrive via the aizeus DLL`. The offroad spawned in **9 s**, the HMG in **9 s**, and the attach took **12 s** with a two-angle camera check.

**Fallback seen in the trace:** queued commands the mission missed are re-sent (`the mission skipped command 153; sent again as 187`). The bridge also switches between the DLL and the file channel by itself (log D, `22:40:59` → `22:41:00`).

## Fault 2: the mission copy was skipped (C)

**Trace:** `21:55:22 NO mission heartbeat yet ... ext folder: 8 waiting (7 older than 6 s - fast channel NOT being read)`, and nothing else.

**Locating it:** the installed mission folder held only `aizeus5/`, the agent's own outbox, with no `mission.sqm`. Arma's `.rpt` for that session never loads a mission; it waits in the menu (`Subscribed query is still running`).

**Change:** INSTALL.md step 4a now copies with `robocopy /MIR` in short lines that can't wrap, and checks for `mission.sqm` with `dir`. The troubleshooting table names this symptom.

**Retest (log D):** `22:31:41 first poll (dll true)`, then `22:31:42 mission connected (fast bridge alive)`.

## Fault 3: the truth check blocked two true lines (D), fixed in code

**Trace:**
```
22:47:27 [THINK ] Second offroad's down in front of you on clear ground, empty and ready.
22:47:27 [WARN  ] truth check (chat:zeus): REFUSED by the truth check: the registry has Offroad (V29) still ALIVE. Don't call it down ...
22:47:42 [THINK ] Second .50 cal's down near you — tripod and all. Now stop collecting them.
22:47:42 [WARN  ] truth check (chat:zeus): REFUSED by the truth check: the registry has Mk30 HMG .50 (V30) still ALIVE ...
```

**Locating it:** `DEAD_CLAIM` in `agent/zeus12/eyes.py` reads "`<name>`'s down" as "destroyed". "Down in front of you" means "placed". The player was told nothing about two vehicles that did exist.

**Change:** [`agent/zeus30/truth30.py`](../../../agent/zeus30/truth30.py), installed from `zeus_v030.py`. A dead-claim refusal is re-checked with "down `<place>`" read as "placed". The enemy and landing checks are not touched.

**Retest:** `agent/tests/test_v030_review.py::TestPlacedIsNotDead`.
- It replays the two exact lines from the trace: they fail without the fix and pass with it.
- Four more placement phrasings pass.
- Four real false-kill claims are **still refused** ("Bravo is down.", "The offroad is destroyed." and others).
- A hovering helicopter called "landed" or "set down" is still refused.

## Agent mistakes found in log D (open)

| Time | Request | What the agent did | Consequence |
|---|---|---|---|
| 22:33:25 | "spwan me an offroadtruck" | Picked "Offroad (Truck)", which resolved to a **van**; replaced 4 min later | 5 min 31 s to the right vehicle |
| 22:39:40 | "stay close to me" (HQ) | Also **spawned an HMG nobody asked for** | Unrequested world change |
| 22:40–22:43 | "spawn me a static machine gun" ×3 | **Moved** that unrequested HMG instead of spawning; the player couldn't find it | 3 failed requests |
| 22:43:44 | "All - Hold fire" (HQ) | Also **attached** the HMG to the offroad, unasked | Unrequested world change |

Pattern: HQ acts on the **previous** conversation instead of the current line. The truth and duplicate guards check *what is said*. They don't check whether an action was requested. A "was this asked for?" check on world-changing tools is the next fix (see [REVIEW_ADDENDUM.md](../../REVIEW_ADDENDUM.md)).
