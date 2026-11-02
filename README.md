# AI Zeus V012

*Built and played 3 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- "Eyes": a sitrep every 8 s per player, and a combat journal of every kill.
- A truth gate against invented enemies and false "wheels down".
- A puppet controller for NPCs (follow, lead, board, hands up).
- A commander that gives enemy groups plays (bound, flank, ambush, hunt, fall back).
- 12 sets with posed people and manned guns; clean memory at every start; helicopters really land.

## What the playtest found

- Played 3 Nov twice (28 and 45 min). No crash.
- The eyes passed the players' test; puppets boarded the helicopter.
- "Two captives" were promised but never created; a camp was built inside a ruined house.
- Enemies stood in the open; two different hostages were both called Dimitris.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v012.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
