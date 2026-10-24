# AI Zeus V009

*Built 24 October 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Buildings first: find_building and garrison_building; bases are refused in open fields.
- Ambience officer: decorates an area within limits.
- Hostages with hold-space to free them; intel on tables; space-bar actions.
- More built-in tools (pylons, time and weather, heal/revive, arsenal box, civilian orders).
- Cost rules: an expensive order is told "over budget" or dropped to a wishlist; thinking only for new orders.
- Background mode with a separate console window.

## What the playtest found

- Short connection tests only.
- Replies still arrived only after alt-tabbing out of Arma.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v009.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
