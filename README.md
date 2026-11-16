# AI Zeus V021

*Built 15-16 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- A full rebuild to the architecture spec: an action gate with ids, epochs and expiry; an automatic in-game self-test that unlocks acting levels L0-L3.
- HQ limited to what it could know; per-player memory.
- Rules learned from recordings of human Zeus sessions (telegraph danger, one warning per fight, no respawn on cleared ground).

## What the playtest found

- Eight short sessions on 16 Nov.
- The self-test passed; nothing was duplicated or popped in.
- But it was too limited to be fun: a quad 100 m away for every vehicle request, canned replies, no operations.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v021.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
