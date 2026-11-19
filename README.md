# AI Zeus V024

*Built 17-19 November, played 19-20 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Talk less: one short sentence per line.
- One task at a time on the map; secret people.
- Operations 2.5-6 km from HQ with diversions on the way.
- Decoration capped; attach v2 with camera checks; helicopters pinned while boarding.

## What the playtest found

- Played 19-20 Nov, 46 min, 76 model calls, $0.32, two players.
- "go" was filtered as an Arma radio callout, so the op waited 9 minutes.
- A missing "warehouse" failed the op twice; no diversions; no room-by-room fight.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v024.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
