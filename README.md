# AI Zeus V029

*Built and played 29 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- The commander briefs in person in the barracks; "move out" starts the op.
- The hunt: three possible buildings, decoys and a getaway car.
- TFAR (HQ hears radio only) and an ACE layer (medical, captives, IEDs, arsenal); the director crash fixed.

## What the playtest found

- Played 29 Nov, 58 min, solo.
- The operation was over in about 15 min: too few enemies, no QRF, the target marked on the map at once.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v029.bat`.
- `mission/`: the matching Arma 3 mission folder(s).
- `voice_agent/`: the TeamSpeak voice agent at this point.

**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
