"""Reconcile (D4 §6.3): evidence -> action states. Status queries after silence. Probes after `done`. Sweeps after
`failed`. Also the query book: every read-only query the agent sends, matched to its answer by id.

Clocks prove nothing: a timeout only schedules a `gate_status` query; a state changes on evidence only.
"""
from __future__ import annotations

from gm.link.outbound import NotReady, QueryCommand

REF_NOT_EXECUTED = ("WRONG_EPOCH", "WRONG_CONTROLLER", "EXPIRED", "CANCELLED", "UNKNOWN_VERB", "DISABLED", "BAD_ARGS")


class QueryBook:
    """Read-only queries: ask(query, args, timeout, callback). The callback gets the answer's `r` (a dict), or None
    when no answer came before the deadline (a late answer is journaled and ignored)."""

    def __init__(self, outbound, ids, health, rec=None, clock=None):
        self.out, self.ids, self.health, self.rec, self.clock = outbound, ids, health, rec, clock
        self.pending: dict = {}           # qid -> (deadline, callback, query)
        self.late = 0
        self.sent = 0
        self.allowed = lambda: True       # set by the app: no query at L0 (T1.7)

    def ask(self, query: str, args: list, timeout: float, cb) -> str:
        qid = self.ids.query()
        now = self.clock()
        if not self.allowed() or self.health.epoch is None or self.health.mode == "blind":
            self.pending[qid] = (now - 1, cb, query)       # answered "nothing" at the next step
            return qid
        try:
            self.out.send_query(QueryCommand(qid, self.health.epoch, query, list(args)))
            self.sent += 1
        except (NotReady, OSError, ValueError):
            self.pending[qid] = (now - 1, cb, query)
            return qid
        self.pending[qid] = (now + float(timeout), cb, query)
        return qid

    def on_answer(self, qid: str, data: dict):
        p = self.pending.pop(qid, None)
        if p is None:
            self.late += 1
            if self.rec is not None:
                self.rec.write("probe", what="late or unknown query answer ignored", qid=qid)
            return
        deadline, cb, _ = p
        if self.clock() > deadline + 0.5:
            self.late += 1
            if self.rec is not None:
                self.rec.write("probe", what="late query answer ignored", qid=qid)
            cb(None)
            return
        cb(data.get("r") if data.get("ok") else None)

    def resend_skipped(self, seq: int, begun: set, checked_upto: int) -> int:
        """2026-11-16 in game: the mission's heartbeat moved past one of our files without running it (no BEGIN). A
        query in it is sent again (queries are free to retry). Gate commands are left to Reconcile (gate_status, then
        the same id again before notAfter). -> the new checked_upto."""
        from gm.link import sqf
        for n, text in list(self.out.written):
            if checked_upto <= n < seq and n not in begun:
                cmd = sqf.parse_command(text)
                # queries are free to repeat; a gate command is too (the mission's ledger never runs an id twice)
                if cmd and (cmd["form"] == "gate" or cmd.get("qid") in self.pending):
                    try:
                        self.out.send_text(text)
                        if self.rec is not None:
                            self.rec.write("probe", what="the mission skipped a command file; sent again", n=n, id=cmd.get("qid") or cmd.get("id"))
                    except (NotReady, OSError, ValueError):
                        pass
        return max(checked_upto, seq)

    def step(self):
        now = self.clock()
        for qid, (deadline, cb, _) in list(self.pending.items()):
            if now > deadline + 0.5:
                del self.pending[qid]
                cb(None)


class Reconcile:
    def __init__(self, store, outbound, qbook, health, registry, probes, rec, clock, cfg, sweeper=None):
        self.store, self.out, self.qb, self.health, self.reg = store, outbound, qbook, health, registry
        self.probes, self.rec, self.clock = probes, rec, clock
        a = (cfg.get("act") or {})
        self.ack_wait = float(a.get("ack_wait_s", 5))
        self.status_first = float(a.get("status_first_s", 5))
        self.status_max = float(a.get("status_max_s", 30))
        self.next_status: dict = {}       # id -> (wall time, interval)
        self.sweeper = sweeper            # callable(record) -> starts a sweep (executor)
        self.faults = None                # gm.act.faults.Faults
        self.listeners: list = []         # callables(record) on every terminal state
        self.claim = ""

    # ---------------------------------------------------------------- lines from the gate
    def on_gate(self, kind: str, key: str, data: dict):
        if kind == "HB":
            self.health.on_gate_hb(data)
            return
        if kind == "Q":
            self.qb.on_answer(str(data.get("q") or key), data)
            return
        if kind == "CLAIM":
            self.claim = str(data.get("c") or "")
            return
        if kind in ("TAGS", "PACKS", "ERR", "RUN"):
            return                        # read by their own consumers
        rid = str(data.get("id") or key)
        r = self.store.get(rid)
        if r is None:
            return                        # not ours (the self-test's raw commands track their own lines)
        if kind == "END" and self.faults is not None and self.faults.take("drop_next_reply"):
            if self.rec is not None:
                self.rec.write("fault", what="dropped an AIZG_END on purpose", id=rid)
            return
        if r.state in ("committed", "not_executed", "failed", "void", "cancelled"):
            return
        if kind == "ACK":
            if r.state in ("sent", "unknown"):
                self._move(r, "accepted", "AIZG_ACK: the mission holds the id as running")
        elif kind == "REF":
            why = str(data.get("why") or "")
            if why == "BUSY" and r.state in ("sent", "unknown"):
                self._move(r, "recorded" if r.state == "sent" else "unknown", "AIZG_REF BUSY: send the same id later")
            elif why in REF_NOT_EXECUTED or why.startswith("GUARD:"):
                if r.state in ("sent", "unknown", "recorded"):
                    self._move(r, "not_executed", f"AIZG_REF {why}: refused before running", result={"refused": why})
        elif kind == "END":
            self._end(r, data, "AIZG_END" + (" (replayed)" if data.get("replay") else ""))

    def _end(self, r, data: dict, src: str):
        st = str(data.get("st") or "")
        prod = [p for p in (data.get("prod") or []) if isinstance(p, dict)]
        res = data.get("res") if isinstance(data.get("res"), dict) else {}
        if st == "done":
            if r.state in ("sent", "accepted", "unknown"):
                self._move(r, "reported", f"{src} done: the mission's claim; a probe decides", products=prod, result=res)
                self.probes.start(r)
        elif st in ("error", "aborted"):
            if r.state in ("sent", "accepted", "unknown"):
                r.products, r.result = prod, res
                if prod and self.sweeper is not None:
                    self.sweeper(r)
                self._move(r, "failed", f"{src} {st}: {str(res.get('why', ''))[:120]}", products=prod, result=res)

    def _move(self, r, state, evidence, **fields):
        self.store.move(r.id, state, evidence, **fields)
        if state in ("committed", "not_executed", "failed", "void", "cancelled"):
            self.next_status.pop(r.id, None)
            for f in self.listeners:
                f(r)

    def probe_result(self, r, ok, evidence: str):
        """Called by the probes: True -> committed; False -> failed (the mission said done; the probe disagrees)."""
        if r.state != "reported":
            return
        if ok is True:
            self._move(r, "committed", evidence)
        elif ok is False:
            if r.products and self.sweeper is not None:
                self.sweeper(r)
            self._move(r, "failed", evidence)
        else:
            r.note = evidence                     # inconclusive: stays reported, never claimed

    # ---------------------------------------------------------------- epoch
    def void_all(self, why: str):
        for r in self.store.open_actions():
            self._move(r, "void", why)

    # ---------------------------------------------------------------- the clock only schedules questions
    def step(self):
        now = self.clock()
        self.qb.step()
        if self.health.mode == "blind":
            return
        for r in self.store.open_actions():
            if r.state == "sent" and r.sent_wall is not None and now - r.sent_wall > self.ack_wait:
                self._move(r, "unknown", f"no AIZG_ACK within {self.ack_wait:g} s; asking the mission")
                self.next_status[r.id] = (now, self.status_first)
            elif r.state == "accepted":
                c = self.reg.get(r.verb)
                if now - r.changed > float(c["mission"]["max_s"]) + 10 and r.id not in self.next_status:
                    self.next_status[r.id] = (now, self.status_first)
            if r.state in ("unknown", "accepted") and r.id in self.next_status:
                at, gap = self.next_status[r.id]
                if now >= at:
                    self.next_status[r.id] = (now + gap, min(self.status_max, gap * 2))
                    self.qb.ask("gate_status", [r.id], 10, lambda ans, r=r: self._status(r, ans))

    def _status(self, r, ans):
        if ans is None or not r.open:
            return
        st = str(ans.get("st") or "")
        t = float(ans.get("t") or 0)
        if st == "running":
            if r.state == "unknown":
                self._move(r, "accepted", "gate_status: running")
        elif st in ("done", "error", "aborted"):
            self._end(r, {"st": st, "res": ans.get("res"), "prod": ans.get("prod")}, "gate_status")
        elif st in ("expired", "cancelled"):
            if r.state in ("unknown", "sent"):
                self._move(r, "not_executed", f"gate_status: {st}")
        elif st == "unknown" and r.state == "unknown":
            if r.not_after is not None and t > r.not_after:
                self._move(r, "not_executed", f"gate_status: unknown at mission clock {t:.0f} > notAfter {r.not_after:.0f}")
            elif r.text:
                try:
                    self.out.send_text(r.text)            # the SAME id: the mission dedups
                    self._move(r, "unknown", "gate_status: unknown before notAfter; the same command sent again")
                    r.sent_wall = self.clock()
                except (NotReady, OSError, ValueError):
                    pass
