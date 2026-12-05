# What we learned from recordings of human Zeus sessions

To find out what a *good* human game master does, we mined four long public recordings of Arma 3 operations run by human Zeus players. The tool is in [`tools/youtube_extractor/`](../tools/youtube_extractor/) (a Google Colab notebook). It cost about **$0.45 for all four videos**.

## How the data was extracted

```
YouTube video ─► captions (free; Whisper on a GPU if the captions are bad)
              ─► transcript with [H:MM:SS] time stamps
              ─► DeepSeek reads it in 10-minute chunks and writes events:
                 time, phase, kind, speaker, quote, what changed, how players reacted, confidence
              ─► spot-check: 10 events checked by hand against the video (stop if fewer than 7 are right)
              ─► still frames (and optionally Gemini) where the picture matters
              ─► Python statistics (quiet stretches, lines per hour, phases) + a summary per video
              ─► a zip of text and frames, brought back to the project
```

## The videos

| Video | Length | Zeus | HQ lines per hour (as extracted) |
|---|---|---|---|
| [Black Wolves](https://www.youtube.com/watch?v=RX1i4nq9iBc) | 1:53 | human | 3.2 |
| [Snow Wind 3](https://youtube.com/live/sg9w7ALOfBY) | 1:34 | human | 2.6 |
| [Tip of the Spear](https://www.youtube.com/live/NA17e8PYESU) | 1:49 | human | 14.3, about 5–7 after correction (half the "HQ" lines were the players' own squad leader) |
| [Aegean Federation](https://www.youtube.com/watch?v=flBGJ71Ac9U) | 2:41 | unknown | 9.7 (a player-led unit) |

**7.9 hours** of recorded play in all. Two more videos (two parts of "Operation Wrath of the Bear") had no usable captions.

## What a good human Zeus did, and what we changed because of it

| Seen in the videos | What we changed in AI Zeus |
|---|---|
| Stayed **silent** through long player-led stretches, even whole fights | Radio-quiet rules, line budgets, "talk less" (V022–V024) |
| Gave **one short intel line**, then went quiet | `release_intel`: HQ learns a fact from a named source and says it once (V022) |
| Answered support requests at once, often with a quick "negative" | Short answers; simple requests done by code in about a second |
| Built pressure with **small things just ahead of the players** (a suspicious car, a bunker, an IED, civilians) rather than by moving big groups | Diversions on every journey: ambushes, checkpoints, a herd, a stranded driver (V024–V025) |
| Talked most in the **endgame** (evacuation, reinforcements) | A QRF after the final fight, a checkpoint on the road home (V030) |
| **Worst-rated moments:** unannounced minefields, warnings that came too late, invisible distant snipers | At most one IED per operation, always signposted; HQ warns before the QRF arrives; nothing spawns in view (V023–V030) |
| Players left alone while they organised themselves were fine | A rule in the brain's instructions: players organising themselves (vehicles, markers, talking) are busy, not bored, so leave them alone (V022) |
| Enemies seemed to come back on a roof the players had cleared | Nothing new appears on ground the players cleared in the last 15 minutes; reinforcements move in from outside (V022) |

## Limits of this evidence

- Three of the four videos come from one community, so this is one style of play.
- Recorded from a player's view: what Zeus placed is guessed from what players said.
- Captions have no speaker names, so "HQ" and "squad leader" were sometimes mixed up.
- Cutting the transcript into 10-minute chunks made quiet stretches and phase lengths unreliable, so **we used the videos for kinds of behaviour, never for exact timings**.

## The data

Everything extracted is in [data/human_zeus_videos/](data/human_zeus_videos/): the cross-video summary (tuning numbers, 20 rewritten HQ phrasings, the typical operation shape), and per video a summary, statistics and **868 events** in all. Full transcripts are left out; the notebook can make them again.

## Using the videos to write better missions with a bigger model

The small model that runs the game never reads this data live. A larger model can use it once, before play, to write a hand-crafted `operation.json`. See [CUSTOMIZATION.md](CUSTOMIZATION.md#5-write-a-mission-with-a-bigger-model).
