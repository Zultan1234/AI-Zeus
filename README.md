# AI Zeus Voice Agent V001

*Built 24 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- A voice test bench: DeepSeek speech-to-text and text-to-speech, a tone agent and audio effects (pitch, rasp, a radio channel).

## What the playtest found

- Offline tests only (14 tests).

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v026.bat`.
- `mission/`: the matching Arma 3 mission folder(s).
- `voice_agent/`: the TeamSpeak voice agent at this point.

**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
