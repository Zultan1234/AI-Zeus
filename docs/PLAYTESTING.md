# Play it and help us improve it

AI Zeus is a research prototype. It gets better only from real games: every version in this repo was built from what the previous playtest showed. If you run a session, **your logs and feedback are the most useful thing you can give us.**

## 1. Run a session
1. Install it with [INSTALL.md](../INSTALL.md) (or follow the [setup video](https://youtu.be/qmvsIQ-y0CE)). Use the no-RHS mission if your group has no mods.
2. Play normally. Some things worth trying:
   - ask Zeus for help in global chat ("zeus can I get a little bird", "put a GMG on the heli door");
   - ask for an operation ("zeus, make an op for 4 of us"), say **go**, and listen to the general's briefing;
   - talk to HQ on side chat ("Overlord, what do we know about Kavala?"), and to people you meet on direct chat.
3. While you play, write down moments worth a look, with the time attached:
   - the host types `/note <what happened>` in the agent console;
   - any player types `note: <what happened>` or `feedback: <what happened>` in game chat.

   The notes are saved to `agent\logs\notes_<date>.md` (`/notes` lists them). They're the most useful notes we get: "Zeus spawned the truck in a wall", "HQ gave away the target", "this was boring for 10 minutes".

## 2. Collect the logs
After the session, double-click **`tools\collect_playtest_logs.bat`**. It copies the newest of each of these into one zip on your Desktop, and refuses to zip anything that looks like an API key:

| File | What it tells us |
|---|---|
| `agent\logs\console_<date>.log` | everything the agent heard, decided and did, second by second |
| `agent\logs\notes_<date>.md` | your notes from during the game |
| `agent\zeus_trace.jsonl` | one line per model call: tokens, cost, tools used, time taken (no chat text) |
| `agent\operations\*.plan.md` | the operation the AI planned |
| `voice_agent\logs\voice_log.jsonl` | what the voice agent heard and said (if you used it) |
| `%LOCALAPPDATA%\Arma 3\*.rpt` | Arma's own log, including script errors |

You can also copy them by hand.

**Privacy:** these logs contain in-game names, chat, and voice transcripts. Ask your players before you send them. Never send `keys.local.bat` or anything from `agent\memory\players\`.

## 3. Tell us how it went
Open an issue in this repository with the **Playtest report** template and attach the zip. The template asks:
- how many players, which mission (RHS or no-RHS), which mods, how long you played;
- what Zeus did well, what went wrong, and roughly when;
- a rating out of 10;
- whether you'd play with it again.

Bugs that aren't about a whole session can go in a **Bug report** issue.

## What we do with it
We read the console log against the game's log, list what went wrong with its cause, fix it in the next version, and add a test so it doesn't come back. That's how the [project history](PROJECT_HISTORY.md) was written.

## Ideas welcome
New tools, operation types, personas, support for other maps and mods: open an issue, or a pull request if you've built it. The design rules in [DESIGN.md](DESIGN.md) explain what we try to keep (code owns structure; the model words and reacts; never claim what the game didn't confirm).
