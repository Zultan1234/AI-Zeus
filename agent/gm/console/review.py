"""Review sheet rows (moved from V020P curator/report.py, unchanged).

The items to rate: every proposed intervention and message, every long quiet period, every decision near a host
marker, a sample of routine HOLDs, one phase check per two minutes, and empty rows for missed opportunities.
Ratings: good / acceptable / bad / unsafe. Phase checks: right / wrong.
"""
from __future__ import annotations

import random
import time

NEAR_MARKER_S = 180           # decisions within this many seconds of a host marker are listed
HOLD_SAMPLE = 15


def hhmmss(t: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t))


def review_rows(path, dec: list, quiet: list, marks: list, asm: list) -> list:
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
    return rows
