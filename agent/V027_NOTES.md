# AI Zeus V027_SPUI: the operation dashboard and voice link

V027_SPUI is V026 plus a **read-only web dashboard** and the link for the TeamSpeak voice bot (Voice Agent V003). The game's own logic is unchanged.

## Start
`start_v027.bat` starts the agent, and the dashboard opens at **http://127.0.0.1:8765**. The dashboard is local to this PC only.

The mission is `AI_ZEUS_TEST_ALTIS_V027`. It is V026 plus `aizeus27.sqf`, which provides the map read-outs.

## The dashboard

**Header**
- Game connection and clock.
- Operation and state.
- **Agent tokens and $ by role:** Zeus, HQ, NPCs, filter, and so on.
- **Voice bot status:** TeamSpeak connected, ElevenLabs credits left, speech-to-text $.

**Map**
- **Map drawn from the game:** terrain and roads are read from Arma once. This takes a few minutes the first time, with progress shown on the dashboard, and is then cached in `sites/map_<world>.png`.
- **Overlay:** towns, HQ, tasks with order arrows and a pulsing current task, planned diversions, players with their heading, characters (dead ones crossed out), and objects.
- **Controls:** layer toggles, pan and zoom.

**Left column**
- Operation brief.
- Task timeline (done, current, next, later).
- Planned events.

**Right column**
- **Command chat:**
  - Shows the live log of what Zeus, HQ and the NPCs said and did.
  - Typing sends an *operator directive*, the same as the console. Example: "Can we change the next objective to Neochori?"
- **People:** players, characters (alive or dead, met or not met).
- **Objects:** objects and attachments.
- **Voice & tokens:** heard and said lines, plus cost.

The dashboard appears as soon as an operation is planned. Before that it shows the game state only.

## Voice rules added to the prompts (token saving)
- Lines that are spoken (HQ radio, NPC speech) are 12 words or fewer; extra detail goes to text.
- Zeus is never voiced. Talking to Zeus is text only.
- Voice input is routed by the agent:
  - Overlord/HQ → HQ;
  - near a civilian (7 m) → that NPC;
  - "Zeus" → ignored;
  - other chatter → a cheap filter keeps at most 2 facts per batch for `remember_player`.

## Config (`v027`)
`dashboard_port`, `open_browser`, `voice_words` 14, `npc_range_m` 7, `chatter_words` 45, `chatter_s` 150, `ts_names`.

## Tests
- Container: `tests/test_v027.py` (13) and the full suite (550, only the known environment failures).
- Device: the V02x tests, 99 OK.
- Voice Agent V003 tests: 10 OK in the container. The device sandbox has no scipy; `start_voice_v003.bat` installs it on Windows.

## [ARMA] Check these in the first session
1. Building the map the first time takes a while (about 400 terrain rows and 1 km road cells).
2. TFAR may mute the bot's TeamSpeak client because it isn't in the game. See the Voice Agent V003 README.
3. In the TeamSpeak plugin, the meaning of the "don't send" bit in the capture callback is unverified. With Continuous Transmission enabled it works either way.
