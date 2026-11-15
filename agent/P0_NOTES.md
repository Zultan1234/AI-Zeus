# Curator prototype V020P — stage P0 (copy and isolate)

Status: built and tested offline. **Nothing in this file has been checked in Arma yet.**

## What this stage is

A copy of Agent_V020 plus one new package (`curator/`) and one entry point (`start_curator.py`). The prototype
**watches only**: it reads the game's `.rpt` log, keeps a session journal and reports what is running. It sends
nothing to the game, calls no model and reads no API key. V020's deciders (Director, ChatAgent, OperationController,
Commander, twists, TownLife, officers, quick path, verifier, vision) are not imported, let alone started.

## How to run

| File | What it does |
|---|---|
| `check_v020p.bat` | Shows the settings and looks for other running AI Zeus agents. Touches nothing |
| `start_v020p.bat` | Starts the watcher. Refuses to start while another agent runs. `/status` shows the control report |
| `run_curator_tests.bat` | The prototype's own tests (`tests/test_curator_p0.py`) |
| `run_tests.bat` | V020's tests, as copied |
| `python start_curator.py --replay <file.rpt>` | Runs an old log through the sensors and prints the report |

Settings: `curator.json` (not `config.json`; that file belongs to the copied legacy code and is not used).

## The control report (`/status`)

Each row is `ok`, `!!` (NOT AS EXPECTED), `??` (UNKNOWN) or `--` (UNOBSERVABLE). Nothing is ever shown as off
without evidence:

- **Python side:** legacy deciders running (by live thread class), legacy modules loaded, V020 `Bridge` objects
  (senders), components built, controller lock, other controllers (re-checked every 10 s).
- **Mission side** (from the new `AIZP_STATUS` line every 10 s): mission name, epoch, each loop switch as the loop
  reads it (`digIn`, `unitCheck`, `autoCleanup`, `legacyImport`), the lists the always-running loops act on
  (`playGroups`, `puppets`, `townsWithLife`), the AIZ3 action lock, command traffic the prototype did not send,
  mission systems that acted (dig-in, unit check, town life, plays), and census differences (`AIZP_CENSUS` every
  60 s: groups, units and vehicles that appeared, were replaced or got new waypoints).
- A report older than 20 s turns every mission row to UNKNOWN. A variable the mission cannot read is reported as
  `missing` and shown UNKNOWN.
- Verdict: `ISOLATED` only when every observable row is ok; else `NOT ISOLATED` or `UNKNOWN - not yet proven`.
- Two rows are always UNOBSERVABLE: `aizeus_tactics.sqf` per-group loops (no counter exists; they start only from
  commands) and vanilla AI / LAMBS (baseline AI, outside the gate by design).

## Mission changes (AI_ZEUS_TEST_ALTIS_V020P.Altis)

Only additive. Every other file is byte-identical to V020 (a test checks this when the folders sit side by side).

- `init.sqf`: `AIZ13_digIn = false;` before any script loads, and `aizeus20p_init.sqf` loaded last.
- `aizeus20p_init.sqf`: waits for the V013/V015/V018 files, then sets `AIZ13_digIn`, `AIZ15_checkOn` and
  `AIZEUS_autoCleanup` to false (M8), logs `AIZP_SWITCHES …`, and starts the status/census loop.
- `aizeus20p.sqf`: epoch token per mission start (`AIZP_EPOCH`), status and census emitters. Read-only: a test
  fails if it contains any command that creates, deletes, moves, orders or shows text.
- The 2,278 old command files in V020's `aizeus5\` folder were not copied.
- `mission.sqm` is V020's, unchanged. The scenario of plan §2 (base, route, village, E1–E4) still has to be placed in
  the Eden editor.

## Controller lock

At start and every 10 s: every `<Agents>\*\zeus.pid` whose process is alive and is Python counts as a running agent;
one shared lock file `%LOCALAPPDATA%\AIZeus\curator.lock` covers prototype copies. **Limit:** V020 does not know about
the prototype. If V020 is started after the prototype, V020 will not refuse; the prototype raises an alarm within
10 s (and on any command traffic in the log). The mission-side claim that makes the mission itself refuse a second
controller is M2, stage P2.

## Not in this stage

No sending, no Bridge, no actions, no model calls, no Assessor/Desk/Mind/Voice, no heartbeat-based action gating,
no claim by controller id (M2), no gated commands (M3–M7). Those are P1/P2 onward.
