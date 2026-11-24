# Voice Agent V002 - talk to an NPC

Start: `start_voice_v002.bat`. The first run installs `sounddevice` for the microphone and speakers.
- DeepSeek key: read from the AI Zeus start .bat.
- ElevenLabs key: read from `Voice_Agents\KEY.txt`.
- Both are read at run time and never copied or printed.

## Who speaks with what
| Speaker | Engine | Why |
|---|---|---|
| NPCs (Kostas, Dora, Benny, your own) | ElevenLabs **Flash v2.5**, 16 kHz, streamed | A real, different voice per NPC. The cheapest ElevenLabs model (half a credit per character). |
| Command voices (Overlord/HQ, later Zeus) | DeepSeek TTS + radio filter | They talk the most, and the radio hides the flat voice. Nearly free. |

## Menu
1. **Talk to an NPC (live).**
   - Press Enter to start talking, Enter again to stop. You can type a message instead.
   - After every answer you see the delay from you stopping to the NPC talking, split into hearing, thinking and voice, plus tokens and credits.
2. **Say a line as an NPC:** a typed line in that NPC's voice.
3. **Command voice:** a typed line as HQ over the radio.
4. **Transcribe** a recording.
5. **Voices:** list your ElevenLabs voices and give an NPC a different one.
6. **Credits** left on ElevenLabs.

## How usage is kept low
- **NPC brain:** a tiny prompt, the same every time (DeepSeek caches it). It remembers the last 3 exchanges only, with no thinking mode and at most 50 output tokens.
- **Line length:** every spoken line is cut to at most 12 words (15 for HQ), at a sentence end.
- **Emotion:** the brain answers `mood|line`. The mood sets ElevenLabs' voice settings (steadiness, speed) at no cost: no emotion tags, no extra characters.
- **Voice choice:** voices are chosen from your account's ready-made voices by matching the NPC's description. This costs no tokens and uses no voice slots.
- **Cache:** every spoken line is cached; saying the same thing again costs nothing and plays instantly.
- **Mic trimming:** silence is trimmed from your recording before it's sent, so recognition is faster.

Settings are in `config.json`: word limits, memory, models. Logs are in `logs/voice_log.jsonl`.
