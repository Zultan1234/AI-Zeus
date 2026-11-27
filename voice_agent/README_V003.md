# Voice Agent V003: the TeamSpeak voice of AI Zeus

V003 works with agent **V027_SPUI**. The bot sits in TeamSpeak as one more client and does two jobs:

**Hearing.** A player is only transcribed while his TeamSpeak mic is transmitting. When the mic is off, nothing is recorded, sent or paid for. Each utterance goes to DeepSeek ASR at about $0.12 per hour of speech. The agent then routes the text:

| The player says… | Where it goes |
|---|---|
| "Overlord, …" (or "HQ", "command") | HQ answers, as if he had typed it on the side channel |
| anything, standing within 7 m of a civilian | that NPC answers |
| "Zeus, …" | ignored, because Zeus is text-only (type in game chat or on the dashboard) |
| everything else | a small, cheap filter keeps at most 2 facts about the player (his "portfolio") so Zeus can surprise him later |

**Speaking.** Everything HQ and the NPCs say in game is spoken into TeamSpeak:
- NPCs use ElevenLabs, with one voice per NPC that is remembered in `npc_voices.json`.
- HQ uses DeepSeek TTS with a radio filter.
- Spoken lines are cut to 14 words or fewer. The chat text stays complete.
- The dashboard shows what the bot heard and said, the ElevenLabs credits left, and the speech-to-text cost.

## Files
- `start_voice_v003.bat` starts the bot. Menu: 1 TeamSpeak bot · 2 Local test (mic + speakers) · 3 NPC demo (from V002) · 4 Transcribe · 5 Voices · 6 Credits.
- `ts_plugin/aizeus_tsbridge_win64.dll` is the TeamSpeak 3 plugin, for the bot's client only. Its source is `aizeus_tsbridge.c`.
- `config.json`. Keys are read at run time: DeepSeek from the agent's start .bat, ElevenLabs from `..\KEY.txt`.

## Try it without TeamSpeak first (2 minutes)
1. Start the agent: `Agents\Agent_V027_SPUI\start_v027.bat`. The dashboard opens at http://127.0.0.1:8765.
2. Start `start_voice_v003.bat` and choose **2**. Press Enter, say *"Overlord, we're at the van"*, then press Enter again.
3. You should see the following:
   - the transcript, routed `-> hq`;
   - HQ's answer in the dashboard chat;
   - HQ's voice in your speakers;
   - the Voice chip on the dashboard turning green.

## TeamSpeak setup: server on Linux (you're admin), bot on your PC

The bot is a **second TeamSpeak 3 client** on your PC, with its own identity, running only our plugin. Install no TFAR in it, and don't use your normal client.

### A. On the server (do this once, as admin)
Use your admin client (right-click the server, then *Permissions*) or ServerQuery.
1. **Create a server group** called `AI Bot`: *Permissions → Server Groups → Add*, copying from "Normal". Give it these permissions:
   - `i_client_talk_power` = 75, or anything at least the TFAR channel's *needed talk power*.
   - `b_channel_join_ignore_password` = ✔, so it can join the TFAR channel without its password.
   - `b_client_ignore_antiflood` = ✔, because the bot talks often.
   - `b_client_use_reserved_slot` = ✔ (optional), so a full server never locks it out.
   - `b_client_is_sticky` = ✗. If your server has a "move AFK people" bot, add this group to that bot's exceptions.
2. **Create a privilege key** for that group: *Permissions → Privilege Keys → Add → Server Group: AI Bot*. Copy the key; it's used once in step B5.
3. No firewall change is needed. The bot connects like any player, on UDP 9987.

### B. On your PC: the bot's TeamSpeak client
1. Run the normal **TeamSpeak 3 client installer** again. On the "Choose install location" page, pick **Portable installation** and a folder such as `C:\TS3_AIZeusBot`. Your normal TeamSpeak stays untouched.
2. **Install the plugin by hand.** Don't double-click the `.ts3_plugin` file, because that installs it into your normal TeamSpeak.
   - Copy `ts_plugin\aizeus_tsbridge_win64.dll` into `C:\TS3_AIZeusBot\config\plugins\` (create the folder if it doesn't exist).
   - Start `C:\TS3_AIZeusBot\ts3client_win64.exe`.
   - Under *Tools → Options → Addons*, tick **AI Zeus Voice Bridge**.
   - If it isn't listed, put the dll in `C:\TS3_AIZeusBot\plugins\` instead and restart the client.
3. **Identity.** Under *Tools → Identities → Add*, create `AI Zeus` with the nickname `Overlord (AI)`. Make it the default.
4. **Audio settings** (*Tools → Options*):
   - **Capture**: set the mode to **Continuous Transmission**, and untick *Echo Reduction*, *Echo Cancellation*, *Remove background noise* and *Automatic gain control*. The plugin also switches these off. Any capture device is fine, because the plugin replaces the mic with the agent's voice and sends nothing when the agent is silent.
   - **Playback**: any device. You can turn this client's volume down in the Windows volume mixer. The plugin listens before the volume is applied.
   - **Hotkeys**: none. Make sure the bot client isn't muted (microphone/speaker icons).
5. **Connect.** Add a bookmark to your server address with the `AI Zeus` identity. On the first connect, enter the privilege key (*Permissions → Use Privilege Key*).
6. **Join the TFAR channel** (TaskForceRadio, or your serious channel) and stay there.

### C. Every session, in this order
1. Arma server + mission `AI_ZEUS_TEST_ALTIS_V027`.
2. `start_v027.bat` (the agent and dashboard).
3. `start_voice_v003.bat`, then **1 TeamSpeak bot**.
4. The bot's TeamSpeak client (`C:\TS3_AIZeusBot`), connected and in the TFAR channel.

On the dashboard, the Voice chip shows **TeamSpeak connected** and the bot's name. In the console, `🎙 mahdi: …` lines appear when somebody talks and `🔊 Kostas: …` lines appear when an NPC speaks.

### Names
TFAR renames everybody's TeamSpeak nickname to their in-game name, so the names usually match. If not, map them in the agent's `config.json` under `v027.ts_names`, for example `{"Mahdi | 1st": "mahdi"}`.

## ⚠ Untested with TFAR: check these first
1. **Can players hear the bot inside the TFAR channel?** TFAR may silence TeamSpeak clients that aren't in the game. If the bot's voice comes out muted:
   - Move the bot to a sibling channel (it then also stops hearing the players).
   - Tell me what happened; there are two fixes to try: a whisper list, or a 2nd "listen" tab.
2. **Hearing.** The bot hears everybody in its channel unfiltered (direct and radio, at any distance), because it has no TFAR. The agent then decides by in-game distance who an NPC hears.
3. **Windows Firewall** may ask about Python and TeamSpeak. Allow *private networks*; all traffic is on localhost UDP 40571/40572.

## Costs (rough)
- Listening: $0.116 per hour of actual speech. One hour of play with players talking 20 % of the time costs about $0.02.
- NPC voices: 0.5 ElevenLabs credit per character. A 12-word line is about 35 credits.
- Repeated lines come from the cache for free.
- Chatter summaries: one tiny DeepSeek call per 45 words of non-command talk, keeping at most 2 facts.
