# AI Zeus V019

*Built 9 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Fixes from the V018 session: only map landmarks can be mandatory; a per-operation model-call limit; status questions never start an op.

## What the playtest found

- One 6-minute run.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v019.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
