# AI Zeus V028 + Voice Agent V004

*Built 27-28 November, played 29 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Spread-out operations: two leads in different towns, then a building to clear.
- Measured spots only; one enemy budget from the player count; phases advance on progress, never on a timer.
- General Harlan's briefing; time and approach choices (night, stealth, undercover).
- Voice Agent V004: NPCs heard only within 10 m; lines played whole.

## What the playtest found

- Played 29 Nov, 37 min, solo with voice.
- The layout and the people lead worked; the final building played well.
- But the director brain crashed on every turn; the informant was named after the player; the general's line was cut.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v028.bat`.
- `mission/`: the matching Arma 3 mission folder(s).
- `voice_agent/`: the TeamSpeak voice agent at this point.

**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
