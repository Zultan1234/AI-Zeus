# AI Zeus V009b

*Built 24 October 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- First DLL bridge (the @AIZeus mod): commands are read with normal Windows file access, because Arma does not see new files while it has focus.

## What the playtest found

- Six short test runs (1-7 min) of the new bridge.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v009b.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
