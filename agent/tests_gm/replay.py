"""Timed replay of a real Arma .rpt through a Session, with a clock driven by the log's own timestamps.

Used by T0.3 (tests_gm/test_wp0_replay.py) to show that V021's moved code reads the two V020P solo sessions of
2026-11-15 exactly as V020P did, and by tests_gm/tools/make_goldens.py, which produced the golden files by running
the same function against V020P's unchanged `curator` package.

The function is written against a small set of injected names so that the very same code drives both packages:
    api = {"Session": ..., "Journal": ..., "load_cfg": ..., "Mind": ... or None, "read": ...}
Nothing here touches the game, the bridge folder or the network.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import tempfile
from pathlib import Path

TS = re.compile(r"^\s*(\d{1,2}):(\d{2}):(\d{2})(?:\.\d+)?\s+")
T0 = 1_000_000.0


def rpt_lines(path: Path):
    """(seconds since the first line, processed line) for every line RptTail would hand to the agent."""
    opener = gzip.open if str(path).endswith(".gz") else open
    first, day, last = None, 0, None
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            raw = raw.rstrip("\r\n")
            m = TS.match(raw)
            if not m:
                continue
            secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            if last is not None and secs + day < last - 6 * 3600:
                day += 86400                                    # the log ran past midnight
            secs += day
            last = secs
            if first is None:
                first = secs
            line = TS.sub("", raw).strip()                     # exactly what RptTail does
            if len(line) >= 2 and line[0] == '"' and line[-1] == '"':
                line = line[1:-1].replace('""', '"')
            if line.startswith(("AIZ", "Error", "File ")):
                yield secs - first, line


def _canon(obj) -> str:
    return hashlib.md5(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:12]


class FakeClient:
    """A deterministic stand-in for the model. Its answers depend only on the call number and the chat line, so the
    same replay through two code bases gets the same answers. It records a fingerprint of every brief it was given."""

    DELIBERATE = [
        {"final": {"read": "quiet", "decision": "HOLD", "hold": {"reason": "nothing to add", "waiting_for": "x",
                                                                   "next_look_s": 200}}},
        {"queries": [{"q": "groups", "near": "players", "within_m": 3000}, {"q": "visible", "place": "E2"},
                     {"q": "check", "intent": {"verb": "move_group", "group": "E2", "to": "Kalithea",
                                               "offset": {"m": 300, "dir": "W"}, "rung": 2}}]},
        {"final": {"read": "long drive", "decision": "ACT", "intents": [
            {"verb": "move_group", "group": "E2", "to": "Kalithea", "offset": {"m": 300, "dir": "W"},
             "purpose": "meet a patrol", "rung": 2, "expect": {"observable": "contact", "within_s": 300}}]}},
        {"final": {"read": "quiet", "decision": "HOLD", "hold": {"reason": "prepare", "next_look_s": 360},
                   "prepared": [{"intent": {"verb": "move_group", "group": "E3", "to": "players",
                                            "offset": {"m": 800, "dir": "away_from_players"}, "purpose": "behind",
                                            "rung": 2}, "trigger": {"type": "quiet_for", "s": 120},
                                 "expiry_s": 600}]}},
        {"final": {"read": "drought", "decision": "ACT", "intents": [
            {"verb": "release_intel", "fact": "a patrol near Kalithea", "source": "intercepted radio",
             "purpose": "intel", "rung": 3, "expect": {"observable": "they head there", "within_s": 300}}]}},
        {"final": {"read": "they are racing", "decision": "HOLD", "hold": {"reason": "let them play"},
                   "standdown": {"declare": True, "for_s": 120, "why": "racing"}}},
    ]

    def __init__(self):
        self.n_delib = 0
        self.prints: list = []

    def json_call(self, system, messages, max_tokens, deadline_s, thinking):
        first = json.loads(messages[0]["content"])
        if "brief" in first:
            if len(messages) == 1:
                self.prints.append(("brief", _canon(first["brief"])))
                obj = self.DELIBERATE[self.n_delib % len(self.DELIBERATE)]
                self.n_delib += 1
            else:
                last = json.loads(messages[-1]["content"])
                self.prints.append(("query_results", _canon(last.get("query_results"))))
                obj = self.DELIBERATE[2]
        else:
            ch, text = first.get("channel"), str(first.get("line") or "").lower()
            who = "hq" if ch in ("side", "command", "group") else "zeus" if ch == "global" else "teammates"
            req = any(w in text for w in ("quad", "car", "vehicle", "ride"))
            obj = {"addressee": who, "act": "request" if req else "question",
                   "topic": "other" if req else "enemy_presence", "about": "", "mood": "neutral",
                   "request_kind": "vehicle" if req else "none", "confidence": 0.9}
        text = "```json\n" + json.dumps(obj) + "\n```"
        return {"obj": obj, "text": text, "usage": {"prompt_tokens": 1000, "completion_tokens": 100},
                "latency_s": 1.0, "cost_usd": 0.0001, "finish": "stop"}


def replay(api: dict, rpt: Path, with_mind: bool, standing_file: Path | None = None) -> dict:
    """Drive one Session through the whole log. Returns the phase timeline, every decision record (the fields
    that matter), the alarm texts and, with the fake model, the brief fingerprints."""
    clock = [T0]
    with tempfile.TemporaryDirectory() as td:
        cfg = api["load_cfg"]()
        if standing_file is not None:
            cfg["mind"]["standing_brief_file"] = str(standing_file)
        cfg["journal_dir"] = td
        j = api["Journal"](Path(td), "C1-replay0")
        client = FakeClient() if with_mind else None
        mind = api["Mind"](cfg, client, journal=j, clock=lambda: clock[0]) if with_mind else None
        s = api["Session"](cfg, j, clock=lambda: clock[0], mind=mind, inline=True)
        s.plane.probes = {"threads": list, "modules": list, "bridges": lambda: 0}
        s.plane.set_conflicts([], True)
        phases, last_phase, next_think = [], None, T0 + 1.0

        def note_phase():
            nonlocal last_phase
            if s.asmt is not None and s.asmt["phase"] != last_phase:
                last_phase = s.asmt["phase"]
                phases.append((round(clock[0] - T0), last_phase))

        for rel, line in rpt_lines(rpt):
            t = T0 + rel
            while next_think <= t:
                clock[0] = next_think
                s.think(clock[0], journal_it=False)
                note_phase()
                next_think += 1.0
            clock[0] = t
            s.feed(line)
            note_phase()
        j.close()
        recs = api["read"](j.path)
    keep = ("id", "trigger", "outcome", "decided_by", "reason", "phase", "vetoes", "waiting_for", "next_checkin_in_s",
            "read", "result")
    decisions = []
    for r in recs:
        if r["kind"] != "decision":
            continue
        d = {k: r.get(k) for k in keep}
        d["t"] = round(float(r["t"]) - T0)            # a decision record carries the Session clock as "t"
        d["intents"] = [{k: i.get(k) for k in ("verb", "group", "destination", "source", "reply", "on_request")}
                        | {"vetoes": [v.get("veto") for v in i.get("vetoes") or []]} for i in r.get("intents") or []]
        decisions.append(d)
    return {"phases": phases, "decisions": decisions,
            "alarms": [r.get("text") for r in recs if r["kind"] == "alarm"],
            "kinds": sorted({r["kind"] for r in recs}),
            "prints": client.prints if client else []}
