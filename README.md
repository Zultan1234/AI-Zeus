# AI Zeus V018

*Built 8-9 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- The operation controller: operations become a durable SQLite workflow (request, idea, approval, plan, binding to real landmarks, tracked jobs, verification, briefing, live, debrief).

## What the playtest found

- Played 16 min.
- Every operation failed: a "bakery" became a mandatory landmark, a model-call limit was hit, a status question started a new op.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v018.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
