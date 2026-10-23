# AI Zeus V008

*Built 23 October, played 24 October 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- World registry (SQLite): every squad, vehicle and character with a description and a state set by the game; agents may only mention what's in it.
- General tools: spawn_vehicle, spawn_units, set_properties, delete_object, teleport, find_class.
- Console and admin orders are "god mode": carried out literally.
- A model router per role; comms batching (2.5 s); a compressed comms context.
- Harsher Zeus with smite; Zeus texts like a human ("u", "wym").

## What the playtest found

- Played 24 Oct, 62 min, 135 model calls, $0.25. Rated 6/10.
- The enemy layout was good; locations and immersion were weak.
- A "commander base" was put in the middle of a field.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v008.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
