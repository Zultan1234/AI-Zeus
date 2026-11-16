"""A tiny cooperative task runner for probes and the self-test. A task is a generator that yields requests:

    ("q", query, args, timeout_s)  -> resumes with the answer's `r` (a dict) or None when nothing came in time
    ("sleep", seconds)             -> resumes after that many seconds
    ("until", predicate, timeout)  -> resumes with True when predicate() is true, False on timeout

and finally returns a value. Nothing here blocks: `step(now)` is called from the main loop.
"""
from __future__ import annotations


class Task:
    def __init__(self, name: str, gen, done=None):
        self.name, self.gen, self.done_cb = name, gen, done
        self.wait = None             # ("q", qid, deadline) | ("sleep", until) | ("until", pred, deadline)
        self.answer = None
        self.finished = False
        self.result = None


class Tasks:
    def __init__(self, qbook, clock):
        self.qbook, self.clock = qbook, clock
        self.items: list = []

    def start(self, name: str, gen, done=None) -> Task:
        t = Task(name, gen, done)
        self.items.append(t)
        self._advance(t, None, first=True)
        return t

    def _advance(self, t: Task, value, first: bool = False):
        try:
            req = next(t.gen) if first else t.gen.send(value)
        except StopIteration as e:
            t.finished, t.result = True, e.value
            if t.done_cb:
                t.done_cb(e.value)
            return
        now = self.clock()
        if req[0] == "q":
            _, query, args, timeout = req
            box = {}
            qid = self.qbook.ask(query, list(args), float(timeout), lambda r, box=box: box.setdefault("r", r))
            t.wait = ("q", box, now + float(timeout), qid)
        elif req[0] == "sleep":
            t.wait = ("sleep", now + float(req[1]))
        elif req[0] == "until":
            t.wait = ("until", req[1], now + float(req[2]))
        else:
            raise ValueError(f"unknown task request {req[0]!r}")

    def step(self):
        now = self.clock()
        for t in list(self.items):
            if t.finished:
                self.items.remove(t)
                continue
            w = t.wait
            if w is None:
                continue
            if w[0] == "q":
                if "r" in w[1]:
                    self._resume(t, w[1]["r"])
                elif now > w[2] + 0.5:
                    self._resume(t, None)
            elif w[0] == "sleep" and now >= w[1]:
                self._resume(t, True)
            elif w[0] == "until":
                if w[1]():
                    self._resume(t, True)
                elif now > w[2]:
                    self._resume(t, False)

    def _resume(self, t: Task, value):
        t.wait = None
        self._advance(t, value)

    def cancel(self, name_prefix: str):
        for t in self.items:
            if t.name.startswith(name_prefix):
                t.finished = True
                try:
                    t.gen.close()
                except Exception:   # noqa: BLE001
                    pass
