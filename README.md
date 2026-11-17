# AI Zeus V023

*Built and played 17 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Attach by key with a ledger (verified in the game).
- A vehicle given to a player stays his; no pop-in where a player can see.
- A survey of named map features (docks, churches...); directions with real distances; one marker per objective; meet and capture tasks.

## What the playtest found

- Played 17 Nov, 40 min, 55 model calls, $0.22.
- Zeus talked too much; the map was cluttered.
- A secret rescue was announced at the start; everything was within 1 km of HQ.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v023.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
