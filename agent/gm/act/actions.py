"""Action records and their states (D4 §6.1). Every change is journaled ("action" records, durable) before it is
applied in memory. Illegal transitions raise. There is no transition out of `unknown` on elapsed time."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

TERMINAL = ("committed", "not_executed", "failed", "void", "cancelled")
OPEN = ("recorded", "sent", "accepted", "reported", "unknown")
LEGAL = {
    "recorded": {"sent", "cancelled", "void", "not_executed"},
    "sent": {"accepted", "reported", "not_executed", "failed", "unknown", "recorded", "void"},
    "accepted": {"reported", "failed", "unknown", "void", "accepted"},
    "reported": {"committed", "failed", "void", "reported"},
    "unknown": {"accepted", "reported", "failed", "not_executed", "sent", "void", "unknown"},
}


class IllegalTransition(Exception):
    pass


@dataclass
class ActionRecord:
    id: str
    verb: str
    purpose: str
    lane: str
    epoch: str
    args: list
    params: dict
    decision: str = ""
    state: str = "recorded"
    not_after: float | None = None
    history: list = field(default_factory=list)
    products: list = field(default_factory=list)
    result: dict | None = None
    sent_wall: float | None = None
    text: str = ""                 # the exact command file text (re-sent unchanged)
    created: float = 0.0
    changed: float = 0.0
    probe: dict = field(default_factory=dict)
    note: str = ""

    @property
    def open(self) -> bool:
        return self.state in OPEN


class ActionStore:
    def __init__(self, journal=None, clock=time.time):
        self.journal, self.clock = journal, clock
        self.items: dict = {}

    def _j(self, **data):
        if self.journal is not None:
            self.journal.write("action", **data)

    def create(self, id_: str, intent, args: list, epoch: str) -> ActionRecord:
        now = self.clock()
        rec = ActionRecord(id=id_, verb=intent.verb, purpose=intent.purpose, lane=intent.lane, epoch=epoch, args=list(args),
                           params=dict(intent.params), decision=intent.decision, created=now, changed=now)
        self._j(id=id_, state="recorded", evidence="written to the journal before sending", verb=intent.verb,
                purpose=intent.purpose, lane=intent.lane, args=list(args), decision=intent.decision)
        rec.history.append(("recorded", now, "written to the journal before sending"))
        self.items[id_] = rec
        return rec

    def move(self, id_: str, state: str, evidence: str, **fields) -> ActionRecord:
        rec = self.items[id_]
        if state not in LEGAL.get(rec.state, set()):
            raise IllegalTransition(f"{id_}: {rec.state} -> {state} ({evidence})")
        if not evidence:
            raise IllegalTransition(f"{id_}: {rec.state} -> {state} without evidence")
        now = self.clock()
        self._j(id=id_, state=state, evidence=evidence, verb=rec.verb, **fields)
        rec.state, rec.changed = state, now
        rec.history.append((state, now, evidence))
        for k, v in fields.items():
            if hasattr(rec, k):
                setattr(rec, k, v)
        return rec

    def open_for_purpose(self, purpose: str):
        for r in self.items.values():
            if r.purpose == purpose and r.open:
                return r
        return None

    def open_actions(self) -> list:
        return [r for r in self.items.values() if r.open]

    def get(self, id_: str):
        return self.items.get(id_)
