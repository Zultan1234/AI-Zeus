"""Runs (D4 §6.7): the minutes-long life of an order whose effect continues (a move, a return, a patrol).

Stages come from the situation report (every 10 s): `moving` when the group gets closer, `arrived` within the
contract's distance, `in_contact` when the players' side knows the group or it knows them, `stalled` after no
movement for the contract's stall time (a stage, never an outcome), `lost` when the group is gone. A run reserves
its group (veto V11) until it ends. Outcomes: completed, interrupted, replaced, lost.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


def _d(a, b):
    try:
        return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))
    except (TypeError, ValueError, IndexError):
        return 1e9


@dataclass
class RunRecord:
    id: str
    kind: str
    target: str
    dest: list | None
    stage: str
    started: float
    last_progress: float
    last_pos: list | None = None
    outcome: str | None = None
    evidence: list = field(default_factory=list)


class Runs:
    def __init__(self, registry, rec, clock):
        self.reg, self.rec, self.clock = registry, rec, clock
        self.items: dict = {}

    def start(self, r):
        c = self.reg.get(r.verb)
        if c["shape"] != "run":
            return None
        for old in self.items.values():                     # a new order replaces the group's open run
            if old.target == r.params.get("group") and old.outcome is None:
                self._end(old, "replaced", f"replaced by {r.id}")
        now = self.clock()
        run = RunRecord(r.id, r.verb, r.params.get("group"), r.params.get("pos"),
                        "patrolling" if r.verb == "patrol_route" else "ordered", now, now)
        self.items[r.id] = run
        self._j(run, "started")
        return run

    def reserved(self, gid: str) -> bool:
        return any(x.target == gid and x.outcome is None for x in self.items.values())

    def _j(self, run, what):
        if self.rec is not None:
            self.rec.write("run", id=run.id, verb=run.kind, group=run.target, stage=run.stage, outcome=run.outcome, what=what)

    def _end(self, run, outcome, why):
        run.outcome = outcome
        run.evidence.append(why)
        self._j(run, why)

    def step(self, world):
        now = self.clock()
        for run in self.items.values():
            if run.outcome is not None:
                continue
            c = self.reg.get(run.kind)["run"] or {}
            g = next((x for x in world.groups if x.get("id") == run.target), None)
            if g is None or not g.get("alive"):
                run.stage = "lost"
                self._end(run, "lost", "the group is gone from the situation report")
                continue
            pos = g.get("pos")
            if (g.get("knows") or 0) >= 1.5 or (g.get("seen") or 0) >= 1.5:
                if run.stage != "in_contact":
                    run.stage = "in_contact"
                    self._j(run, "contact")
                continue
            moved = run.last_pos is None or _d(pos, run.last_pos) > 5
            if moved:
                run.last_progress = now
            run.last_pos = pos
            if run.kind != "patrol_route" and run.dest is not None and _d(pos, run.dest) <= float(c.get("arrive_m", 40)):
                run.stage = "arrived"
                self._end(run, "completed", f"within {c.get('arrive_m', 40)} m of the destination")
            elif now - run.last_progress > float(c.get("stall_s", 60)):
                if run.stage != "stalled":
                    run.stage = "stalled"
                    self._j(run, "no movement: stalled (not a failure)")
            elif moved and run.stage in ("ordered", "stalled"):
                run.stage = "moving" if run.kind != "patrol_route" else "patrolling"
                self._j(run, "moving")
