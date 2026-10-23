# AI Zeus V008

An AI game master for Arma 3. V008 is V007 plus the notes from the V007 playtest, and the "world registry"
design. It pairs with the mission **AI_ZEUS_TEST_ALTIS_V008**.

## How to run

1. Put your key(s) in **start_v008.bat** (only `DEEPSEEK_API_KEY` is required).
2. Start Arma 3 (with **-filePatching**) and host **AI_ZEUS_TEST_ALTIS_V008** on Altis.
3. Double-click **start_v008.bat**, wait for `mission connected`, then type orders in the console.
   Console orders are **god mode**: carried out literally, never blocked by the pacing limits.

`run_tests.bat` runs the offline tests. The console text and a heartbeat line every 30 s go to `logs\console_<date>.log`.

## API keys and models (start_v008.bat + config.json "models")

| Key | Used for |
|---|---|
| `DEEPSEEK_API_KEY` | everything by default (`deepseek-flash`) |
| `OPENROUTER_API_KEY` | any role you set to `"provider": "openrouter"` in config.json |
| `CODER_API_KEY` + `CODER_PROVIDER` + `CODER_MODEL` | the skill builder (e.g. Claude: provider `anthropic`) |

If an optional key is missing, that role uses the main DeepSeek key.
Thinking mode is on only for the Director and the mission designer. Comms, officers, characters and
compression use the fast mode, for replies in a few seconds. The roles are director, consult, officer,
designer, hq, gm, npc, ambient, compress and coder; for example `"hq": {"provider": "openrouter", "model": "..."}`.

## What changed from V007 (playtest notes)

| Note | V008 |
|---|---|
| Arma callouts ("Injured", "Contact - …", "2 - Regroup") reached HQ | Filtered in the mission (sentenceType, AI senders) and again in Python |
| Comms only worked with the console in front | Above-normal priority, Windows power throttling off, a heartbeat in the log to confirm |
| Slow comms | Fast models without thinking; HQ and Zeus answer in a few seconds |
| Too many tokens / memory grows | The Director's view is capped (`obs_max_chars`), memory capped, dead units dropped |
| Several keys, OpenRouter, a coder key | A model router per role (above) |
| The Little Bird took 8 tasks | General tools: `spawn_vehicle` (any vehicle by name, empty or crewed), `spawn_units`, `set_properties` (refuel/repair/rearm/lock/...), `delete_object`, `teleport`, `find_class` |
| Hallucinations, dead things "alive", "refugees by the well" | **World registry** (SQLite): every squad, vehicle and character with a description, what they know and a state set by the game. Agents may only mention what's in it, and `lookup` checks claims |
| "Marek" shown as "Nikos" in game | `brief_npc` renames the unit in game to the registry name |
| Comms touched tasks and made duplicates | Comms only talks and reads the registry; anything that changes the world goes through `ask_director` |
| Several players at once | Messages are batched (2.5 s); one reply covers everyone |
| Comms memory | A separate comms context; a light model compresses it once it reaches ~3k tokens, then it refills |
| More lenient (the mortar truck) | Operator/admin orders are god mode; fun requests lean yes |
| Harsher Zeus, kill/teleport/lightning | Harsher persona; `smite` (warning / wound / lightning / kill). Kill and lightning on players only under an operator or admin order (`"admins": ["yourname"]` lets you order it in game with `@zeus`) |
| Texting like a human | Zeus in global chat types lowercase with "u", "wym", "ngl", "lol" |
| React to the environment | The mission reports deaths and destroyed vehicles; player deaths and civilians shot by players reach the Director |

## Settings (config.json)

`models`, `admins`, `features` (new: `registry`, `comms_context`, `comms_batching`), `comms_ctx_max_tokens` (3000),
`batch_window_s` (2.5), `obs_max_chars` (7000), `world_db` / `keep_world` (the registry resets each start unless
`keep_world` is true), plus everything from V007.

## Files
- `zeus_v008.py`: agents, tools and app
- `zeus8\`: `models.py` (router), `registry.py` (SQLite world), `livesync.py`, `comms.py` (comms context), `voices.py`
- `zeus6\`, `zeus5\`: task board, verifier, governor, officers, designer, persona; runtime
- Mission: `aizeus8.sqf` (general tools, smite, rename, kill events), `aizeus8_init.sqf`, `initPlayerLocal.sqf` (callout filter)
