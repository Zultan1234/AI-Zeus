# AI Zeus V022

*Built 16-17 November, played 17 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Back to V020's tools with one brain: one queue for chat, orders, planned events and game events.
- operation.json: an operation file the owner edits; a plan made before play with 4-8 planned events.
- HQ knows only what HQ knows (release_intel with a source); per-player memory kept from V021.

## What the playtest found

- Played 17 Nov, 33 min, 56 model calls, $0.11.
- "Attach" was reported but never happened; "the docks" were a field at the airport.
- Objectives completed at once; a person in the story never existed.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v022.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
