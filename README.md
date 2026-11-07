# AI Zeus V014

*Built 7 November, played 8 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- 2,461 compositions (ZEC/ALiVE, Eden imports) with build_scene.
- A site database of measured places; screenshot vision.
- An operation record with a promise check; mod factions; passive enemies; a kart course.

## What the playtest found

- Played 8 Nov, about 60 min, 120 model calls, $0.32.
- The operation designer crashed; a bunker scene clipped through a town.
- Guards ended up under floors; vision looks were wasted on the host's own view; swapped vehicles went into walls.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v014.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
