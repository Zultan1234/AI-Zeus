# AI Zeus V025

*Built and played 20 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Diversions owned by code, placed on the road ahead while players travel.
- Every operation has a building to clear room by room.
- A map janitor; anyone can say "go"; give_kit; /note for feedback.

## What the playtest found

- Played 20 Nov, 22 min, two players, 34 kills.
- Tasks completed falsely (after a teleport, a respawn, intel taken 2 km away).
- The AI was too accurate; a gun on a truck floated.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v025.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
