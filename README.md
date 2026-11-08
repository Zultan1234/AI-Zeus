# AI Zeus V016

*Built and played 8 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- The AI camera: a small picture-in-picture view that the agent screenshots and a vision model checks.
- Placements are verified by the camera (CAMERA CHECK).

## What the playtest found

- Played 8 Nov, 52 min, 73 model calls, $0.09.
- The camera worked and caught a bad move.
- Zeus was rude; replies were lost; the story's landmarks didn't match the ground.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v016.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
