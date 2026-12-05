# Installing AI Zeus

▶ **Video walkthrough:** [setup and demo](https://youtu.be/qmvsIQ-y0CE).

Only the **host** (the player who hosts the Arma mission) runs AI Zeus. Other players just join the server and, for voice, the same TeamSpeak server. Everything runs on **Windows**.

---

## 1. What you need

| Thing | Notes |
|---|---|
| Windows 10/11 | The agent, the DLL bridge and the TeamSpeak plugin are Windows-only |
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
1. Download or clone this repository somewhere permanent, e.g. `C:\AIZeus\`.
2. Install the Python packages the agent uses (the start script also installs `mss` and `pillow` automatically):
   ```
   python -m pip install mss pillow
   ```

---

## 3. API keys (do this once)

No keys are stored in the repository. Put them in **one local file**:

1. In the repository root, **copy `keys.example.bat` to `keys.local.bat`**.
2. Open `keys.local.bat` in Notepad and paste your keys between `=` and the closing quote:
   ```bat
   set "DEEPSEEK_API_KEY=sk-...your key..."
   set "ELEVENLABS_API_KEY=sk_...your key..."   (optional, NPC voices)
   ```
3. Save it. `keys.local.bat` is listed in `.gitignore`, so git will never upload it. **Never commit it, never paste it into an issue, never share it.**

Both start scripts load this file. If you prefer, set `DEEPSEEK_API_KEY` and `ELEVENLABS_API_KEY` as Windows environment variables instead: *Start → “Edit environment variables for your account”*.

---

## 4. Install the mission
1. Copy `mission\AI_ZEUS_TEST_ALTIS_V030.Altis` (RHS) **or** `mission\AI_ZEUS_TEST_ALTIS_NORHS_V030.Altis` (no mods) into your missions folder:
   `Documents\Arma 3\mpmissions\` (or `OneDrive\Documents\Arma 3\mpmissions\` if your Documents folder is on OneDrive).
2. Open `agent\config.json` in a text editor and set:
   - `"mission_dir"`: the full path of that mission folder, with **double backslashes**, e.g.
     `"C:\\Users\\YOU\\Documents\\Arma 3\\mpmissions\\AI_ZEUS_TEST_ALTIS_V030.Altis"` (or `..._NORHS_V030.Altis`);
   - `"arma_dir"`: leave empty if Arma is in the default Steam folder; otherwise e.g. `"D:\\SteamLibrary\\steamapps\\common\\Arma 3"`;
   - `"admins"`: your in-game name, e.g. `["yourname"]`. Admins’ `@zeus` orders and radio calls are carried out literally. **Note:** with names in this list, only admins can say “go” to start an operation.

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
1. Your own TeamSpeak, then the bot’s TeamSpeak (if you use voice).
2. **Arma 3 Launcher:**
   - your mods;
   - **BattlEye OFF**;
   - the parameter **`-filePatching`**;
   - don’t start the game yet.
3. Double-click **`agent\start_v030.bat`**.
   - Start it **before** Arma: it installs the DLL into the Arma folder.
   - The dashboard opens at http://127.0.0.1:8765.
4. *(Voice, optional)* `voice_agent\start_voice_v004.bat` → choose **1 TeamSpeak bot**. The first run installs numpy, scipy and sounddevice.
5. Start Arma and **host** the mission you installed (`AI_ZEUS_TEST_ALTIS_V030` or `AI_ZEUS_TEST_ALTIS_NORHS_V030`). Your friends join.
6. The agent console should show `mission connected (fast bridge alive)` and `orders now arrive via the aizeus DLL`.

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

**An operation:**
1. Ask for one; Zeus shows the idea; say **go**.
2. Gather in the barracks with General Harlan (blue Briefing flag on the map) and choose your time and approach.
3. Say **move out**.
4. **Nudge** when needed, e.g. “send more enemies”, “focus on the buyer task”.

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
