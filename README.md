# AI Zeus V020

*Built and played 9 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Hotfix: an operation hung in PLANNING; a step that crashes 3 times now fails the op with a message.

## What the playtest found

- Played 27 min.
- Two operations failed to build; the third went live and ended in a successful debrief.
- An outside architecture review later measured 17 min 36 s from request to playable.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v020.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
