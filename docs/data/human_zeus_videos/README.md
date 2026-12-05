# Human-Zeus video data

The data we extracted on 16 November 2026 from four public recordings of Arma 3 operations, using [`tools/youtube_extractor`](../../../tools/youtube_extractor/). It covers **7.9 hours of footage**, cost **$0.45** of DeepSeek, and produced **868 events**. What we learned from it is written up in [docs/HUMAN_ZEUS_VIDEOS.md](../../HUMAN_ZEUS_VIDEOS.md).

| File | What it is |
|---|---|
| [`INDEX.md`](INDEX.md) | The four videos: length, view, who was Zeus, number of events |
| [`ALL_VIDEOS_SUMMARY.md`](ALL_VIDEOS_SUMMARY.md) | Tuning numbers across videos, HQ phrasings, the typical operation shape, good and bad patterns |
| `<video id>/summary.md` | One video: its phases, what Zeus and HQ did, what players liked and disliked |
| `<video id>/stats.json` | Counts per event kind, HQ lines per hour, quiet stretches by phase, phase lengths |
| `<video id>/events.jsonl` | One event per line (format below) |
| `<video id>/looks.jsonl` | Answers from a vision model about short stretches of the video, where the picture mattered |

## Event format

```json
{"t": "0:02:15", "phase": "contact", "kind": "other", "speaker": "player",
 "quote": "They're on the on the hill.", "what": "Player reports enemy presence on a hill.",
 "zeus_change": "", "reaction": "neutral", "confidence": 0.8, "needs_video": false,
 "chunk_start": "0:00:05", "chunk_phase": "contact"}
```

- `phase`: staging, briefing, movement, contact, recovery, downtime, ending.
- `kind`: `player_reaction` (351), `other` (174), `player_request` (148), `hq_line` (62), `brief_line` (61), `quiet_stretch` (42), `twist` (16), `world_change` (14). No `zeus_action` was logged: what Zeus placed can only be inferred from what players said.
- `reaction`: how players took it: neutral (530), negative (187), none (59), unclear (50), positive (42).
- `confidence`: the extracting model's own confidence. Speaker labels are guesses, because captions don't name speakers.

## What is left out, and why

- **Full transcripts and captions** are not included: they reproduce other people's speech at length. Re-run the notebook to get them.
- **Two more videos** (two parts of "Operation Wrath of the Bear") were tried but had no usable captions.
- The fourth video (Aegean Federation) may have had an AI Zeus, so it was left out of the human-Zeus tuning numbers.

## Using it

- To write better missions with a larger model, see [CUSTOMIZATION.md, section 5](../../CUSTOMIZATION.md#5-write-a-mission-with-a-bigger-model).
- To compare an AI Zeus session with these, the agent's own logs use the same ideas: phases, HQ lines per hour, quiet stretches.

The videos belong to their creators. We used them only for analysis.
