# AI Zeus for Arma 3

An AI game master that runs an Arma 3 session in place of a human Zeus. It builds operations, places
forces, answers players on the radio as an HQ officer, plays the civilians you talk to, flies
helicopter extractions, sends support teams that actually drive in, and checks in the game that what
it promised really happened.

This repository contains **version V006**: the Python agent plus the Arma 3 mission it works with.

![Architecture](docs/architecture.png)

---

## How it works (short)

Two parts talk to each other through files. No mods or extensions are needed.

| Part | Where it runs | What it does |
|---|---|---|
| **Mission** (`mission/AI_ZEUS_TEST_ALTIS_V006.Altis`) | Inside Arma 3 (SQF) | Writes the game state, chat and events to the Arma log (`.rpt`), and runs the commands the agent sends |
| **Agent** (`agent/`) | A console window on the same PC (Python) | Reads the log, decides with an AI model (DeepSeek), and writes small command files into the mission folder |

The agent has several AI roles: the **Director** (Zeus/command), the **HQ officer** (talks to players),
**task officers** (plan → act → verify → fix for each job), and an **op designer** (builds multi-phase
missions). Plain code handles the checking (the **verifier**) and the limits (the **pacing governor**).

---

## Requirements

- **Windows** PC with **Arma 3** (vanilla, no mods needed). The mission is on **Altis**.
- **Python 3.10 or newer**: https://www.python.org/downloads/ (tick "Add python.exe to PATH" during install).
  Only the standard library is used, so there's nothing to `pip install`.
- A **DeepSeek API key**: https://platform.deepseek.com (API keys page).

---

## Setup

### 1. Get the files
Download this repository (green **Code** button → **Download ZIP**, then unzip) or `git clone` it.

### 2. Install the mission
Copy the folder `mission/AI_ZEUS_TEST_ALTIS_V006.Altis` into your Arma 3 **mpmissions** folder:

```
C:\Users\<you>\Documents\Arma 3\mpmissions\
```

- If your Documents folder is in OneDrive, it is `C:\Users\<you>\OneDrive\Documents\Arma 3\mpmissions\`.
- If you use a non-default Arma profile, it is `Documents\Arma 3 - Other Profiles\<profile>\mpmissions\`.
- Create the `mpmissions` folder if it doesn't exist.

Keep the folder name ending in `.Altis`, or Arma will not list it.

### 3. Put in your API key
Open `agent\start_v006.bat` in Notepad and replace `PASTE-YOUR-KEY-HERE` with your DeepSeek key:

```bat
set "DEEPSEEK_API_KEY=sk-your-key-here"
```

The key lives **only in this file**. **Never commit it to GitHub.** If you fork this repo, keep
your key out of commits (see "Keeping your key private" below).

### 4. Point the agent at the mission
Open `agent\config.json` and set `mission_dir` to the folder you copied in step 2, using double backslashes:

```json
"mission_dir": "C:\\Users\\<you>\\Documents\\Arma 3\\mpmissions\\AI_ZEUS_TEST_ALTIS_V006.Altis",
```

Leave `rpt_dir` empty (`""`) and the agent finds the Arma log folder by itself
(`%LOCALAPPDATA%\Arma 3`). Set it only if your logs are somewhere else.

To check the setup, open a command prompt in the `agent` folder and run:

```
python zeus_v006.py --check-config
```

It should say `mission folder exists: True | API key: found via start_v006.bat`.
(It reads the key from `start_v006.bat`, so `--check-config` works without starting the bat.)

### 5. (Optional) Run the offline tests
Double-click `agent\run_tests.bat`. This needs no Arma and no API key. All tests should pass (2 are skipped).

---

## Playing

1. Start Arma 3. Adding the **-filePatching** launch parameter is recommended
   (Launcher → Parameters → Advanced → "Enable file patching").
2. **Multiplayer → Host Server**, choose **Altis**, select **AI_ZEUS_TEST_ALTIS_V006**, and start it.
3. Double-click **`agent\start_v006.bat`**.
4. Wait for `mission connected (fast bridge alive)` in the console.
5. Give an order by typing it in the console, for example:
   ```
   Set up an operation in Telos for the players, 20 minutes, make it challenging.
   ```

### Talking to the AI in game

| You write in... | Who answers |
|---|---|
| **Side / Group / Command / Vehicle** chat | HQ (Captain Lena Varga, callsign Overlord) on the radio. Ask for extraction, support, intel... |
| **Direct** chat | The civilian standing next to you (within 15 m), in character |
| **Global** chat | Zeus, the game master (out of character) |
| `*an action*` in any chat | Zeus judges it like a tabletop GM: `*search the desk for intel*`, `*attach the crate to the car*` |
| `@zeus <order>` | An order for the Director, the same as typing in the console |

### Console commands
`/status /orders /op /tasks /plan /features /skills /auto /trace /quit /help`

`start_v006.bat --auto` lets Zeus act on its own between your orders.

---

## Settings (`agent/config.json`)

| Setting | What it does |
|---|---|
| `features` | Switch parts on or off: `task_board`, `verifier`, `honest_comms`, `spatial`, `task_officers`, `comms_director_link`, `governor`, `mission_designer`, `persona`, `pilot_voice`. If something misbehaves, switch it off and keep playing. |
| `temperatures` | Creativity per AI role: low for decisions and tools, higher for talk |
| `governor` | Limits: running tasks, force actions per time window, hint spacing, AI unit ceiling |
| `hq_persona`, `pilots` | Name, callsign and personality of the HQ officer; pilot callsigns |
| `persona`, `hq_tone` | How Zeus behaves as a game master |
| `director_model`, `chat_model`, ... | DeepSeek model names |
| `autonomous`, `ambient_hints` | Act without orders; occasional "gut feeling" hints |

---

## Logs and files created at runtime

These are written into the `agent` folder while playing and are ignored by git (`.gitignore`):
`logs\console_*.log` (send this when reporting a bug), `zeus_trace.jsonl`, `zeus_tasks.json`,
`zeus_memory.json`, `comms_memory.json`, `zeus_v006.db`. Inside the mission, the command files
`aizeus*/c_*.sqf` / `cmd_*.sqf` are also created at runtime.

---

## Keeping your key private

`start_v006.bat` ships with a placeholder. After you put your key in, stop git from tracking your
changes to it:

```
git update-index --skip-worktree agent/start_v006.bat
```

Before every push, check that `git diff --cached` shows no `sk-...` key.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `No API key` | Put the key in `start_v006.bat` (step 3) |
| Never says `mission connected` | `mission_dir` is wrong, or the mission isn't running. The `.rpt` log should contain `AIZ5_READY` and `AIZ6_INIT` |
| `mission did not read the command` | The game is paused (Esc menu) or not running |
| Script errors in the `.rpt` | Send the `.rpt` file (`%LOCALAPPDATA%\Arma 3`) together with `logs\console_*.log` |

---

## Repository layout

```
agent/
  start_v006.bat        start the agent (your API key goes here)
  run_tests.bat         offline tests
  config.json           settings
  zeus_v006.py          agents, tools, app
  zeus5/                runtime: file bridge, world state, memory, model client, skill system
  zeus6/                V006: console fix, task board, verifier, governor, task officers, designer, persona
  skills/               skill library (JSON)
  tests/                offline tests (no Arma / no API)
mission/
  AI_ZEUS_TEST_ALTIS_V006.Altis/   the Arma 3 mission (copy to mpmissions)
docs/
  architecture.png
```

## Status

V006 has been played live once. Notes for the next version: less HQ chatter, no duplicate support,
friendly AI that answer on direct chat, encounters on the way to objectives, reading player map
markers.
