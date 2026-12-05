# Installing AI Zeus

▶ **Video walkthrough:** [setup and demo](https://youtu.be/qmvsIQ-y0CE).

Only the **host** (the player who hosts the Arma mission) runs AI Zeus. Other players just join the server and, for voice, the same TeamSpeak server. Everything runs on **Windows**.

---

## 1. What you need

| Thing | Notes |
|---|---|
| Windows 10/11 | The agent, the DLL bridge and the TeamSpeak plugin are Windows-only |
| Git | Optional, to clone the repository: https://git-scm.com (or download the ZIP) |
| **Python 3.10+** | From python.org, with **“Add python.exe to PATH”** ticked. Check with `python --version` |
| Arma 3 | Host in **Windowed or Borderless** mode (the AI camera screenshots the game window) |
| **DeepSeek API key** | Required: https://platform.deepseek.com → API keys. A one-hour 4-player mission cost about $0.24 |
| ElevenLabs API key | Optional, for NPC voices: https://elevenlabs.io |
| TeamSpeak 3 **3.5.x** | Optional, for voice. The plugin is built for 3.5.x (API 24); a 3.6.x build is included |

### Arma mods (Arma 3 Launcher)
There are **two versions of the mission**; pick one:

| Mission | Mods needed |
|---|---|
| `AI_ZEUS_TEST_ALTIS_V030` | CBA_A3, RHSAFRF, RHSUSAF, RHSGREF, RHSSAF; it also uses ACE3 and TFAR |
| `AI_ZEUS_TEST_ALTIS_NORHS_V030` | **none**: vanilla Arma 3 |

- **ACE3** *(work in progress)* and **TFAR** are optional with the no-RHS mission: AI Zeus detects both.
- **Nice to have:** Zeus Enhanced, A3 Thermal Improvement, CH View Distance.
- **Load the RHS mission without RHS and it won’t work:** Arma drops its units, and you spawn on an empty map at the corner. Use the no-RHS mission instead.

---

## 2. Get the files
Open **cmd** (Start → type `cmd`) and run, one line at a time:
```
cd C:\
git clone https://github.com/Zultan1234/AI-Zeus.git AIZeus
cd AIZeus
python -m pip install mss pillow
```
- No git? Download the repository as a ZIP from GitHub (**Code → Download ZIP**) and unzip it; rename the unzipped `AI-Zeus-main` folder to `C:\AIZeus`.
- Any other folder works too; the steps below use `C:\AIZeus`.

---

## 3. API keys (do this once)

No keys are stored in the repository. Put them in **one local file**:

1. In cmd, inside `C:\AIZeus`:
   ```
   copy keys.example.bat keys.local.bat
   notepad keys.local.bat
   ```
2. Paste your key after `DEEPSEEK_API_KEY=` (and optionally the ElevenLabs key), then save and close:
   ```bat
   set "DEEPSEEK_API_KEY=sk-...your key..."
   set "ELEVENLABS_API_KEY=sk_...your key..."   (optional, NPC voices)
   ```
3. Save it. `keys.local.bat` is listed in `.gitignore`, so git will never upload it. **Never commit it, never paste it into an issue, never share it.**

Both start scripts load this file. If you prefer, set `DEEPSEEK_API_KEY` and `ELEVENLABS_API_KEY` as Windows environment variables instead: *Start → “Edit environment variables for your account”*.

---

## 4. Install the mission
**4a. Copy the mission into Arma.** Don't skip this: without it Arma has no mission to load, and the agent waits forever on `NO mission heartbeat`.

In the same cmd window, still inside `C:\AIZeus`, run these lines **one at a time** (each is one line; if a line wraps when you paste it, join it back up before pressing Enter):
```
set "MP=%USERPROFILE%\Documents\Arma 3\mpmissions"
if not exist "%MP%" set "MP=%OneDrive%\Documents\Arma 3\mpmissions"
echo %MP%
set "M=AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis"
robocopy "mission\%M%" "%MP%\%M%" /MIR
dir "%MP%\%M%\mission.sqm"
```
- `echo %MP%` shows your missions folder. If it is wrong (Arma never created it, or your Documents folder is elsewhere), set it yourself: `set "MP=D:\path\to\Documents\Arma 3\mpmissions"`. Arma creates `mpmissions` the first time you open the editor or host a game.
- For the **RHS** mission, use `set "M=AI_ZEUS_TEST_ALTIS_V030.Altis"` instead.
- **Check:** robocopy's summary shows `Failed: 0` in every row, and `dir` prints one line with `mission.sqm` and its size. If it says *File Not Found*, the copy didn't happen; run the robocopy line again. `/MIR` makes the destination an exact copy and never asks questions, so re-running it is safe.

**4b. Tell the agent where the mission is.**
```
notepad agent\config.json
```
Set these lines (keep the quotes and commas; use **double backslashes** in paths):
```json
"mission_dir": "C:\\Users\\YOUR_NAME\\Documents\\Arma 3\\mpmissions\\AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis",
"admins": ["YOUR_IN_GAME_NAME"],
```
- `mission_dir` is the folder `echo %MP%\%M%` prints, with every `\` doubled.
- `admins`: your in-game name. Admins' `@zeus` orders are carried out literally, and only admins can say **go** to start an operation.
- `arma_dir`: leave empty if Arma is in the default Steam folder; otherwise e.g. `"D:\\SteamLibrary\\steamapps\\common\\Arma 3"`.

Save, then check the file is still valid JSON:
```
python -m json.tool agent\config.json > nul && echo OK
```
It must print `OK`. If it shows an error, fix the quotes, commas or `\\` on the line it names.

**4c. (Optional) Your own operation.** `agent\operation.json` holds an example operation. To write your own (briefing, Zeus's persona, secrets only Zeus knows), see [docs/CUSTOMIZATION.md](docs/CUSTOMIZATION.md). Set `"players"` to how many of you will play.

---

## 5. Optional: the TeamSpeak voice bot *(work in progress)*

The bot is a **second TeamSpeak 3 client** on the host PC, running only the AI Zeus plugin.
- It transcribes each player only while that player’s mic is transmitting.
- It speaks HQ’s and the NPCs’ lines into its own mic.
- NPC lines are whispered only to the players within 10 m.

### 5a. On the TeamSpeak server (as admin)
1. *Permissions → Server Groups → Add* a group called `AI Bot` (copy it from “Normal”), and give it:
   - `i_client_talk_power` = 75 (or at least the channel’s needed talk power);
   - `b_channel_join_ignore_password` = on;
   - `b_client_ignore_antiflood` = on;
   - whisper power (`i_client_whisper_power`).
2. *Permissions → Privilege Keys → Add* a key for `AI Bot` and copy it.

### 5b. On the host PC
1. Run the TeamSpeak 3 installer again and choose **Portable installation** to `C:\TS3_AIZeusBot`. Your own TeamSpeak stays untouched.
2. Copy the plugin by hand into `C:\TS3_AIZeusBot\config\plugins\`:
   - `voice_agent\ts_plugin\aizeus_tsbridge_api24_win64.dll` for TeamSpeak **3.5.x**;
   - `aizeus_tsbridge_win64.dll` for **3.6.x**.
3. Start the bot’s `ts3client_win64.exe` → *Tools → Options → Addons* → tick **AI Zeus Voice Bridge**.
4. Create an identity `AI Zeus` with the nickname `Overlord (AI)`, and make it the default.
5. *Options → Capture*:
   - choose **Continuous Transmission**;
   - turn off echo reduction, echo cancellation, noise removal and automatic gain.
6. Connect, use the privilege key (*Permissions → Use Privilege Key*), and join the TFAR channel.

### 5c. Two TeamSpeak clients on one PC
- Both copies of TeamSpeak 3 read one shared registry value: `HKLM\Software\TeamSpeak 3 Client` → `ConfigLocation` (0 = user folder, 1 = install folder).
- Start **your own** TeamSpeak first.
- Then start the bot with `ts3client_win64.exe -nosingleinstance` while `ConfigLocation` is set to 1, and set it back to 0 afterwards. A small admin batch file can do this for you.
- If your own TeamSpeak later says it *“cannot write to the configuration file”*, set `ConfigLocation` back to 0.

### 5d. TFAR
- **TFAR mutes the bot** for every player because the bot isn’t in the game. Each player right-clicks **Overlord (AI)** in their own TeamSpeak and chooses **Unmute**, once per session.
- With TFAR, HQ hears a player only while he transmits on a long-range radio.

---

## 6. Every session: the start order
1. *(Voice, optional)* your own TeamSpeak, then the bot's TeamSpeak.
2. **Arma 3 Launcher:**
   - **BattlEye OFF** (it blocks the agent's DLL);
   - under *Parameters*, tick **`-filePatching`**;
   - the mods for your mission (none for the no-RHS mission);
   - don't press Play yet.
3. **Arma video settings** (once): **Borderless Window** or Windowed. A view distance of about 1500 and object distance of about 1000 keep it smooth.
4. Double-click **`C:\AIZeus\agent\start_v030.bat`**.
   - Always start the agent **before** Arma: it installs a small DLL into the Arma folder. Look for `DLL installed` or `DLL up to date` in the console.
   - The dashboard opens in your browser at http://127.0.0.1:8765.
5. *(Voice, optional)* `voice_agent\start_voice_v004.bat` → choose **1 TeamSpeak bot**. The first run installs numpy, scipy and sounddevice.
6. Start Arma → **Multiplayer → Host** → choose the mission (`AI_ZEUS_TEST_ALTIS_NORHS_V030` or `AI_ZEUS_TEST_ALTIS_V030`) → pick a slot → **Continue**. Your friends join.
7. After 2–3 minutes the agent console shows `orders now arrive via the aizeus DLL` and `mission connected (fast bridge alive)`. From then on, everything happens in the game chat.
8. **Keep Arma focused** (click into the game window). Orders arrive only while Arma has focus.

Run only **one** AI Zeus agent at a time.

---

## 7. Playing

| You | Who answers |
|---|---|
| Type in **global chat** | **Zeus**, the game master (text only): vehicles, kits, attachments, “make an op for 4 people” |
| Type in **side chat** or talk on the **TFAR long-range radio** | **HQ “Overlord”** (voiced) |
| Type in **direct chat** or speak near a person | the **NPC** next to you (voiced, 10 m) |
| `*action*` in chat | Zeus rules on a physical action |
| `@zeus <order>` (admins), the agent console, or the dashboard’s command box | an operator order (“nudge”), carried out literally |

### A 5-minute demo
Type each line in **global chat** (that's Zeus) and wait for the reply before the next one:

| Type in global chat | What should happen |
|---|---|
| `spawn me an offroad truck` | An offroad parks next to you (about 10 s) |
| `spawn me a static machine gun` | A .50 HMG on a tripod (about 10 s) |
| `attach the machine gun to the offroad truck` | The HMG is mounted on the truck bed and checked with the AI camera (about 12 s). Get in the gunner seat and fire |
| `lightning strike the tank in front of us` (look at the friendly tank at base) | Zeus refuses: that tank is yours. The bolt lands beside it |
| `spawn me some ally troops` | A 4-man friendly fireteam (about 7 s) |
| `ambush us heavily` | Enemy trucks come from two towns, about a minute away. Fight them from the mounted gun |

Phrases that misbehaved in testing: "snipers" (wrong faction) and "invade the mission" (refused).

### An operation
1. Ask for one, in global chat or in the **dashboard's command box** (http://127.0.0.1:8765), e.g. `make an operation for 1 player near Gravia, normal difficulty`.
2. Zeus first shows the **idea** (a short pitch). Nothing is built until an admin says **go**.
3. Say **go**. It builds the sites, the enemies, the people and the briefing.
4. Walk to the barracks (the blue **Briefing** flag on the map). General Harlan briefs you and asks when (now / dusk / night) and how (loud / stealth / undercover).
5. Say **move out**.
6. **Nudge** when needed, e.g. "send more enemies", "focus on the buyer task".

The dashboard also shows the live map, what the agents are doing, what each call costs, and each player's memory summary.

**Useful settings** (`agent\config.json`):
- `v030.players_default` / `v030.difficulty`: group size and difficulty when the request doesn’t say.
- `v026.ai_accuracy`: enemy aim (0.18; try 0.3 for a harder game).
- `v029.ace_arsenal.enabled`: the ACE Arsenal box at HQ.
- `v029.tfar.mode`: `auto`, `on` or `off`.

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| “No DeepSeek key found” | Create `keys.local.bat` in the repository root (step 3) |
| `could not update aizeus_x64.dll - Arma is running` | Arma was started before the agent: quit Arma, restart the agent, then Arma |
| `dll false`, `old extension 'aizeus 1.0'` | An old AI Zeus DLL is loaded: quit Arma, start the agent first, then Arma; untick any old `@AIZeus` mod |
| `JSONDecodeError` when the agent starts | A typo in `config.json`: run the `json.tool` check (step 4b) and fix quotes, commas or `\\` |
| The mission doesn't appear in Arma, or `NO mission heartbeat` | The mission copy is incomplete or in the wrong folder: rerun the `robocopy` and `dir` lines (step 4a) |
| Zeus says "mission did not read the command" | Arma lost focus, or the DLL isn't used: click into Arma; if it persists, restart in order (agent, then Arma) |
| A reply takes more than 15 s | Model latency; wait, or try again |
| “NO mission heartbeat” / nothing happens | Check `mission_dir`, the `-filePatching` parameter and BattlEye off; start the agent before Arma |
| Orders only arrive after alt-tab | The DLL isn’t being used: BattlEye off, no old `@AIZeus` mod ticked, agent first |
| Nobody hears the bot | Each player unmutes “Overlord (AI)”; check the bot’s talk power and that the plugin is ticked |
| Nobody hears NPCs | The bot’s group needs whisper power; you must be within 10 m of the NPC |
| `HitEngine` script error | An RHS model config warning; harmless |
| Logs | Agent: `agent\logs\`. Arma: `%LOCALAPPDATA%\Arma 3\Arma3_x64_<date>.rpt` |

**Offline tests** (no Arma needed), run in `agent\`:
```
python -m unittest discover -s tests -p "test_v0[23]*.py"
```

---

## 9. After your session
Please send us your logs and feedback: double-click `tools\collect_playtest_logs.bat`, then open a **Playtest report** issue on GitHub. See [docs/PLAYTESTING.md](docs/PLAYTESTING.md). To change the mission, the operation or the personas, see [docs/CUSTOMIZATION.md](docs/CUSTOMIZATION.md).
