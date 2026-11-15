# AI Zeus V020P (prototype)

*Built 13-15 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- A prototype after an outside architecture review: a "curator" that thinks but does not act (shadow mode).
- Scheduled check-ins, prepared moves, a single decision desk with vetoes, a mission-side action gate with epochs.
- Host markers during play (/fun, /boring, /good, /bad) to rate decisions.

## What the playtest found

- Shadow sessions on 15 Nov.
- 86% of AI decisions rated good or acceptable, 0 unsafe.
- The model once invented a motive for the player.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v020p.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
