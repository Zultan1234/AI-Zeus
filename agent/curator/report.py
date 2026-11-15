"""Session report and review list from one journal (plan 6.4, roadmap Step 1 review sheet).

usage:  python -m curator.report [journal.jsonl]        (default: the newest session journal)

Writes next to the journal:
  report_<session>.md   timeline, phases, markers, stand-downs, check-ins, decisions, quiet stretches
  review_<session>.csv  the items to rate (opens in Excel): every proposed intervention and message, every long quiet
                        period, every decision near a host marker, a sample of routine HOLDs, one phase check per
                        two minutes, and empty rows for missed opportunities.
                        Ratings: good / acceptable / bad / unsafe. Phase checks: right / wrong.
"""
from __future__ import annotations

import csv
import random
import sys
import time
from pathlib import Path

from curator import config as cconfig
from curator.journal import read

QUIET_REVIEW_S = 360          # quiet stretches longer than this are listed for review (not a failure)
NEAR_MARKER_S = 180           # decisions within this many seconds of a host marker are listed
HOLD_SAMPLE = 15


def hhmmss(t: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t))


def build(path: Path) -> tuple[str, list]:
    recs = read(path)
    if not recs:
        return "empty journal", []
    t0, t1 = recs[0]["t"], recs[-1]["t"]
    asm = [r for r in recs if r["kind"] == "assessment"]
    dec = [r for r in recs if r["kind"] == "decision"]
    marks = [r for r in recs if r["kind"] in ("host_marker", "host_note")]
    for m in marks:                      # notes carry no phase: take the latest assessment before them
        if "phase" not in m:
            prev = [a for a in asm if a["t"] <= m["t"]]
            m["phase"] = prev[-1]["phase"] if prev else "?"
    alarms = [r for r in recs if r["kind"] == "alarm"]
    chat = [r for r in recs if r["kind"] == "chat"]

    # phase timeline (from assessments, which are written at least every 10 s and on every change)
    spans, cur, since = [], None, None
    for r in asm:
        if r["phase"] != cur:
            if cur is not None:
                spans.append((cur, since, r["t"]))
            cur, since = r["phase"], r["t"]
    if cur is not None:
        spans.append((cur, since, asm[-1]["t"]))
    per_phase = {}
    for ph, a, b in spans:
        per_phase[ph] = per_phase.get(ph, 0) + (b - a)

    # quiet stretches: "since_event_s" grows until something meaningful happens; each run's peak is one stretch
    quiet, prev, prev_r = [], None, None
    for r in asm:
        s = (r.get("features") or {}).get("since_event_s") or 0
        if prev is not None and s < prev and prev >= QUIET_REVIEW_S:
            quiet.append((prev_r["t"] - prev, prev, prev_r))
        prev, prev_r = s, r
    if prev is not None and prev >= QUIET_REVIEW_S:
        quiet.append((prev_r["t"] - prev, prev, prev_r))

    # stand-down periods
    sd_periods, open_sd = [], None
    for r in asm:
        sd = r.get("standdown")
        if sd and open_sd is None:
            open_sd = (r["t"], sd.get("source"), sd.get("evidence"))
        elif not sd and open_sd is not None:
            sd_periods.append((open_sd[0], r["t"], open_sd[1], open_sd[2]))
            open_sd = None
    if open_sd:
        sd_periods.append((open_sd[0], asm[-1]["t"], open_sd[1], open_sd[2]))

    L = [f"# Session report {path.stem}", "",
         f"- From {hhmmss(t0)} to {hhmmss(t1)} ({round((t1 - t0) / 60, 1)} min). Stage: shadow (nothing was sent).",
         f"- Assessments: {len(asm)}. Decisions: {len(dec)} "
         f"({sum(1 for d in dec if d.get('outcome') == 'HOLD')} HOLD). Host markers/notes: {len(marks)}. "
         f"Chat lines heard: {len(chat)}. Alarms: {len(alarms)}.", "",
         "## Time per phase", ""]
    for ph, secs in sorted(per_phase.items(), key=lambda x: -x[1]):
        L.append(f"- {ph}: {round(secs / 60, 1)} min")
    L += ["", "## Phase timeline", ""]
    L += [f"- {hhmmss(a)}–{hhmmss(b)} {ph}" for ph, a, b in spans]
    L += ["", "## Host markers and notes", ""]
    L += [f"- {hhmmss(m['t'])} {m.get('marker', 'note')}: {m.get('text', '')} (Zeus thought: {m.get('phase', '?')})"
          for m in marks] or ["- none"]
    L += ["", "## Stand-down periods", ""]
    L += [f"- {hhmmss(a)}–{hhmmss(b)} source {src}: {ev}" for a, b, src, ev in sd_periods] or ["- none"]
    L += ["", f"## Quiet stretches over {QUIET_REVIEW_S // 60} minutes (listed for review, not failures)", ""]
    L += [f"- from {hhmmss(a)} for {round(s / 60, 1)} min, phase {r['phase']}" for a, s, r in quiet] or ["- none"]
    calls = [r for r in recs if r["kind"] == "model_call"]
    unavail = [r for r in recs if r["kind"] == "model_unavailable"]
    if calls or unavail:
        dl = sorted(d["model"]["latency_s"] for d in dec if isinstance(d.get("model"), dict)
                    and d["model"].get("latency_s") is not None)
        p90 = dl[int(0.9 * (len(dl) - 1))] if dl else None
        cost = sum(float(c.get("cost_usd") or 0) for c in calls)
        hours = max((t1 - t0) / 3600, 1e-6)
        L += ["", "## Model", "",
              f"- Calls: {len(calls)} ({sum(1 for c in calls if c.get('call') == 'deliberate')} deliberate, "
              f"{sum(1 for c in calls if c.get('call') == 'interpret')} interpret). Unavailable: {len(unavail)}.",
              f"- Cost: ${cost:.4f} (${cost / hours:.3f} per hour). Decision time incl. queries: p90 {p90} s "
              f"(target 20 s), max {dl[-1] if dl else None} s."]
        L += [f"- unavailable: {hhmmss(u['t'])} {u.get('call')}: {u.get('error')}" for u in unavail[:10]]
    L += ["", "## Decisions", ""]
    for d in dec:
        L.append(f"- {hhmmss(d['t'])} {d['id']} [{d['trigger']}] {d.get('outcome')} by {d.get('decided_by')}: "
                 f"{d.get('reason', '')} (phase {d.get('phase')}, vetoes {d.get('vetoes')})")
        if d.get("read"):
            L.append(f"  - read: {d['read']}")
        for i in d.get("intents") or []:
            L.append(f"  - intent: {i.get('verb')} {i.get('group') or i.get('voice') or ''} -> "
                     f"{i.get('destination') or i.get('purpose') or ''}"
                     + (f" VETOED: {'; '.join(v['reason'] for v in i['vetoes'])}" if i.get("vetoes") else ""))
    if not dec:
        L.append("- none")

    # review items
    items = []
    acts = [d for d in dec if d.get("outcome") in ("ACT", "SPEAK")]
    for d in acts:
        items.append(("intervention" if d["outcome"] == "ACT" else "message", d))
    for a, s, r in quiet:
        items.append(("quiet_period", {"t": a, "id": "-", "trigger": "-", "outcome": f"quiet {round(s / 60, 1)} min",
                                       "reason": f"phase {r['phase']}", "phase": r["phase"]}))
    near = [d for d in dec if d not in acts and any(abs(d["t"] - m["t"]) <= NEAR_MARKER_S for m in marks)]
    for d in near:
        items.append(("near_marker", d))
    holds = [d for d in dec if d not in acts and d not in near and d.get("outcome") == "HOLD"]
    random.Random(path.name).shuffle(holds)
    for d in sorted(holds[:HOLD_SAMPLE], key=lambda x: x["t"]):
        items.append(("hold_sample", d))
    rows = []
    for kind, d in sorted(items, key=lambda x: x[1]["t"]):
        would = d.get("outcome", "")
        if d.get("intents"):
            would += ": " + "; ".join(f"{i.get('verb')} {i.get('group') or i.get('voice') or ''} "
                                      f"{i.get('destination') or i.get('purpose') or ''}".strip() for i in d["intents"])
        rows.append({"time": hhmmss(d["t"]), "kind": kind, "decision": d.get("id", "-"), "trigger": d.get("trigger", ""),
                     "zeus_did_or_would_do": would, "why": (d.get("read") + " | " if d.get("read") else "") + d.get("reason", ""),
                     "phase_zeus_saw": d.get("phase", ""), "rating (good/acceptable/bad/unsafe)": "", "comment": ""})
    last = None
    for r in asm:
        if last is None or r["t"] - last >= 120:
            last = r["t"]
            f = r.get("features") or {}
            rows.append({"time": hhmmss(r["t"]), "kind": "phase_check", "decision": "-", "trigger": "-",
                         "zeus_did_or_would_do": f"thought: {r['phase']}",
                         "why": f"quiet {f.get('since_event_s')} s, speed {f.get('mean_speed_kmh')} km/h, "
                                f"nearest enemy {f.get('nearest_enemy')}",
                         "phase_zeus_saw": r["phase"], "rating (good/acceptable/bad/unsafe)": "(right/wrong)", "comment": ""})
    rows.sort(key=lambda x: x["time"])
    for _ in range(5):
        rows.append({"time": "(time)", "kind": "missed_opportunity", "decision": "-", "trigger": "-",
                     "zeus_did_or_would_do": "(what a good Zeus would have done)", "why": "", "phase_zeus_saw": "",
                     "rating (good/acceptable/bad/unsafe)": "", "comment": ""})
    return "\n".join(L) + "\n", rows


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    jdir = Path(cconfig.load()["journal_dir"])
    path = Path(argv[0]) if argv else max(jdir.glob("session_*.jsonl"), key=lambda p: p.stat().st_mtime)
    text, rows = build(path)
    stem = path.stem.replace("session_", "")
    rp, cp = path.with_name(f"report_{stem}.md"), path.with_name(f"review_{stem}.csv")
    rp.write_text(text, encoding="utf-8")
    with open(cp, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["time"])
        w.writeheader()
        w.writerows(rows)
    print(f"report: {rp}\nreview: {cp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
