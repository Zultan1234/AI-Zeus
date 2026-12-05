# Data behind the numbers

Small CSV files with the measurements quoted in the README and the evaluation. Player names are replaced by letters or roles; no chat text is included.

| File | What it holds |
|---|---|
| `playtests.csv` | Every recorded session: date, version, stage (1–4), minutes played, model calls, DeepSeek cost, number of players, result |
| `ratings.csv` | Every rating out of 10 we collected |
| `offline_tests.csv` | Size of the offline test suite over time |
| `decision_review_v020p.csv` | The 7 AI decisions the owner rated in the V020P prototype session (86% good or acceptable) |
| `final_session_v030.csv` | All measurements from the final 4-player game |
| `player_memory_stats.csv` | How much the agent remembered about each player after the last games (anonymised) |
| `requests_2026-12-05.csv` | Every request of the two 5 December sessions, with what happened, seconds to the result, outcome and who was at fault |
| `baseline_rules_2026-12-05.csv` | The same 26 requests routed by a rules-only baseline, against the agent's first action (made by `tools/baseline/rules_baseline.py`) |
| [`traces/`](traces/) | Raw agent console logs of four 5 December sessions (anonymised, nothing removed) and the faults traced through them |
| [`human_zeus_videos/`](human_zeus_videos/) | What we extracted from 4 recordings of human-Zeus operations: summaries, statistics and 868 events |

Two sessions (V020P and V021) were many short runs; their minutes are estimates (about 60 each). The last row (5 December) is the session recorded for the setup video. An empty cell means the log did not record that value.
