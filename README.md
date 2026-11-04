# AI Zeus V013

*Built 3 November, played 4 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Town life: walkers, market, police, animals, sounds, panic.
- Twists on the way; quick requests limited during an operation.
- A promise check; enemies dig in and use cover.
- One story person is one entity; sets on clear ground.

## What the playtest found

- Played 4 Nov, 57 min, 122 model calls, $0.18.
- A player joining counted as a death; the RHS faction failed.
- A large operation was slow and silent; the bridge flapped between channels.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v013.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
