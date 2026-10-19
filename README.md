# AI Zeus V007

*Built and played 20 October 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Less is more: quiet radio (30 words max, 45 s between unsolicited calls, silence during contact).
- Duplicate guard: the same request gets the existing task's status instead of a second task.
- Nearby help: the closest friendly medic or engineer walks over instead of a truck from far away.
- Anyone within earshot answers direct chat: civilians, friendly soldiers, pilots.
- Encounters on the road (civilian checkpoint, broken-down car, refugees, a small patrol).
- The players' own map markers can be used as locations.

## What the playtest found

- Played 20 Oct, 61 min.
- Arma's automatic radio callouts ("Contact!") reached HQ as if a player had said them.
- Replies were slow and the context kept growing.
- The Little Bird helicopter took 8 tasks to set up.
- The AI described things that didn't exist ("refugees by the well").

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v007.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
