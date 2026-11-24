# Voice Agent V001

A command-line test bench for AI Zeus voices: DeepSeek speech-to-text, DeepSeek text-to-speech, and a small "tone agent" that decides how a line should sound.

## Start
Double-click `start_voice_v001.bat`.
- The first run installs `numpy` and `scipy`.
- The DeepSeek key is read at run time from the AI Zeus start file (`../../Agents/Agent_V026/start_v026.bat`, set in `config.json` → `key_files`). It is never copied here.

## Menu
| Option | What it does |
|---|---|
| **1 Transcribe** | Drag a recording into the window, or a folder to transcribe every recording in it.<br>WAV works as is. mp3, m4a, ogg and flac need ffmpeg (`winget install ffmpeg`).<br>Prints the text, the recognition time, how that compares to the clip's length, and the cost. Recordings over 110 s are split at a quiet moment. |
| **2 Speak a line** | Type the line, then the tone (who is speaking and how, e.g. "nervous old fisherman, scared of the soldiers").<br>The tone agent picks the male (`tide`) or female (`stella`) voice and the emotions. It rewrites the line to be *spoken* that way (pauses "...", stammers "I- I", sighs) and sets the effect weights. Then DeepSeek speaks it, the effects are applied, and it plays and saves. |
| **3 Tweak** | Change weights by hand, e.g. `pitch_semitones=-2 formant=0.9 rasp=0.4 channel=radio`. `voice=stella` and `text="..."` also work.<br>Only a new voice or new text calls DeepSeek again; weight changes reuse the cached base voice. |
| **4 / 5** | Play the last line again / play the plain base voice and then the finished one. |

## Weights
| Weight | Range | What it does |
|---|---|---|
| `pitch_semitones` | −5…5 | Higher or lower voice |
| `formant` | 0.82…1.2 | "Head size" (0.88 big heavy man, 1.1 young). The strongest cue for "a different person" |
| `speed` | 0.75…1.35 | Faster or slower, without changing the pitch |
| `bass_db`, `treble_db` | −8…8 | Tone colour |
| `rasp` | 0…1 | Throat roughness |
| `breath` | 0…1 | Airy, whispery |
| `tremolo` | 0…1 | Shaky loudness |
| `vibrato` | 0…1 | Wavering pitch |
| `reverb` | 0…1 | A room around the voice |
| `channel` | `none` / `radio` / `phone` / `megaphone` | `radio` adds hiss and an end squelch |
| `volume_db` | −12…0 | Quieter |

## Emotions
DeepSeek's speech has no emotion setting, so emotion goes in two ways:
- **The words**: the delivery rewrite.
- **The sound**: each emotion (fear, panic, anger, sad, tired, pain, drunk, nervous, whisper, ...) pushes the weights its way, scaled by intensity. The agent's own numbers win; the emotion fills in whatever it left out.

## Files
- `out/`: finished WAVs and transcripts.
- `cache/`: plain base voices.
- `logs/voice_log.jsonl`: every run, with timings and the plan.

## Tests
`cd tests && python -m unittest test_voice_v001`: 14 offline tests. They check pitch, speed and formant accuracy on a synthetic voice, and run the CLI end to end with a fake DeepSeek.
