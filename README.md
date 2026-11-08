# AI Zeus V015

*Built 8 November 2026. Part of the project history; the latest version is on the main branch's last commit.*

## What changed compared with the previous version

- Ground awareness: scene manifests (what each structure is, its floors, tower tops).
- Guards posted like a human Zeus (on guns, tower tops, top floors).
- Whole-footprint placement (no clipping); a compound-scale area map; place_vehicle and replace_vehicle.
- An attempt at an AI camera through Arma's render-to-texture.

## What the playtest found

- Nine short technical runs.
- The render-to-texture camera never delivered a usable picture and was dropped.

## In this snapshot

- `agent/`: the agent of this version (Python). Start file: `agent/start_v015.bat`.
- `mission/`: the matching Arma 3 mission folder(s).


**API keys were removed.** Put your own key in the start file's `set "DEEPSEEK_API_KEY="` line (never commit it), or set it as a Windows environment variable.
