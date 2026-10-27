# AI Zeus V010

*Built 27 October, played 28 October 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Stateless DLL in the game folder: no mod needed; several delivery channels with resend.
- Chat from every player reaches the agent.
- Rescue flow: the hostage is obvious, follows you and gets in your vehicle.
- Action rulebook: the same situation always gets the same answer.
- Code shortcut: simple requests done by code in about 1 s.
- Tactics officer (LAMBS) and 14 new skills (convoy, road ambush, IED, minefield, QRF, HVT...).

## What the playtest found

- Played 28 Oct, 84 min, 204 model calls, $0.25, with a second player.
- The alt-tab problem is gone.
- An allowGetIn crash; a hostage op with a plain civilian; objectives marked clear too early; slow helicopter moves.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v010.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
