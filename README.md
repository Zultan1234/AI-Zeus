# AI Zeus V027_SPUI + Voice Agent V003

*Built 25-27 November, played 27 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- A web dashboard (live map, tasks, people, tokens and cost, command box).
- The TeamSpeak voice bot (Voice Agent V003): hears each player, speaks for HQ and NPCs.

## What the playtest found

- Played 27 Nov, 49 min (op 29 min), solo with voice, $0.21.
- Elements were placed by compass offsets, so one objective was 500 m out to sea.
- A moved objective kept its old success check, so the op stalled 13 min.
- About 35 enemies for one player; spoken lines were cut mid-sentence.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v027.bat`.
- `mission/`: the matching Arma 3 mission folder(s).
- `voice_agent/`: the TeamSpeak voice agent at this point.

**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
