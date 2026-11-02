# AI Zeus V011

*Built 29 October, played 1 and 2 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Location tools; decoration presets (27 compositions); a map drawer.
- Attach anything; fuzzy enemy counts; a Greek culture guard for Altis; surrender by talking.
- A no-RHS version of the mission.

## What the playtest found

- Played 1 Nov (63 min) and 2 Nov (74 min).
- The DLL bridge was solid all session.
- Arma crashed at the end (tbb4malloc).
- The building search was broken by a SQF bug, so "buildings first" never ran.
- A helicopter hovered while HQ said "wheels down"; a character named Yannis spawned as Petros.
- Empty vehicles counted as enemies; Zeus kept asking about a player from the day before.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v011.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
