# AI Zeus Voice Agent V002

*Built 24 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Talk to an NPC with a microphone: NPCs on ElevenLabs (one voice each), HQ on DeepSeek TTS with a radio filter; lines cached and kept short.

## What the playtest found

- Tested locally with a microphone.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v026.bat`.
- `mission/`: the matching Arma 3 mission folder(s).
- `voice_agent/`: the TeamSpeak voice agent at this point.

**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
