"""Desk (moved from V020P curator/desk.py, unchanged in behaviour): triggers, check-in schedule, vetoes, budgets,
prepared moves and decision records.

The Desk only DECIDES. It has no way to send anything; in WP0 every outcome is recorded as what Zeus WOULD do.

Flow with a model: a trigger makes a PENDING record; the Session runs the model in the background (one call in
flight); `finish` applies the answer: every intent is resolved to a position by Python and checked against the
vetoes NOW; vetoed intents are recorded with their reason; prepared moves are stored (at most two) and re-checked
when their trigger fires. Without a model each check-in is HOLD `no_model_yet`.

The rules live in triggers.py, schedule.py, vetoes.py, budgets.py, prepared.py, requests.py and decisions.py; this
class holds the Desk's state under V020P's attribute names and calls them in V020P's order.
"""
from __future__ import annotations

from gm.act.resolve import resolve_dest, toward_players
from gm.desk import budgets, decisions, prepared, requests, schedule, triggers, vetoes
from gm.desk.vetoes import PERCEIVABLE, VETOES  # noqa: F401  (re-exported)

SET_PIECES = ("qrf", "convoy", "mortar_team", "sniper_team", "vehicle_patrol", "road_ambush", "ied", "minefield", "hvt",
              "downed_aircraft")


class Desk:
    def __init__(self, cfg: dict, start: float, mind=None, control=None):
        self.cfg, self.d = cfg, cfg["desk"]
        self.mind = mind                 # anything truthy means "a model is available" (the Session runs it)
        self.control = control           # ControlPlane, for veto 5
        self.n = 0
        self.decisions: list = []
        self.next_checkin = start + self.d["checkin_s"]["staging"]
        self.last_phase = None
        self.last_call = -1e9
        self.recovery_checkin_due = None
        self.last_perceivable = None     # time of the last GM-initiated perceivable change (shadow: a "would ACT")
        self.last_standdown = None
        self.last_drought = False
        self.urgent_seen = 0.0
        self.in_flight = None            # the PENDING decision a model call is working on
        self.prepared: list = []         # {"intent", "trigger", "expires", "by", "blocked_logged"}
        self.last_read = None
        self.centres: list = []          # (t, players centre) for players_heading_toward

    # ------------------------------------------------------------------ vetoes
    def active_vetoes(self, asmt: dict, now: float) -> list:
        return vetoes.active(self, asmt, now)

    def check(self, intent: dict, asmt: dict, w, now: float) -> list:
        """The veto and feasibility report for a draft intent (also the read-only `check` query). Executes nothing."""
        return vetoes.check(self, intent, asmt, w, now)

    def _resolve(self, intent: dict, w, on_request: bool = False) -> dict:
        it = dict(intent)
        if it.get("verb") == "spawn_vehicle":
            it["on_request"] = on_request
            pos = w.resolve(it.get("near"))
            if pos is not None:
                it["pos"] = pos
            it["destination"] = w.describe(pos) if pos is not None else f"unknown place {it.get('near')!r}"
        if it.get("verb") == "speak" and on_request:
            it["reply"] = True
        if it.get("verb") in SET_PIECES:                       # V021 batch 2: V020 set pieces at named places
            pos, where = resolve_dest({"verb": "move_group", "to": it.get("at") or it.get("to"), "offset": it.get("offset")}, w)
            if pos is not None:
                it["pos"] = pos
            it["destination"] = where
            if it.get("verb") in ("qrf", "convoy"):
                fp, _ = resolve_dest({"verb": "move_group", "to": it.get("from")}, w)
                if fp is not None:
                    it["from_pos"] = fp
        if it.get("verb") == "spawn_group":                    # V021 WP8: a place, optionally offset
            pos, where = resolve_dest({"verb": "move_group", "to": it.get("at"), "offset": it.get("offset")}, w)
            if pos is not None:
                it["pos"] = pos
            it["destination"] = where
        if it.get("verb") in ("move_group", "rest_group"):
            pos, where = resolve_dest(it, w)
            if pos is not None:
                it["pos"] = pos
            it["destination"] = where
            it["toward_players"] = toward_players(it, w)
        return it

    # ------------------------------------------------------------------ records
    def _record(self, trigger: str, asmt: dict, now: float) -> dict:
        return decisions.record(self, trigger, asmt, now)

    def _done(self, rec: dict) -> dict:
        return decisions.done(self, rec)

    # ------------------------------------------------------------------ triggers and decisions
    def tick(self, asmt: dict, w, now: float) -> list:
        """Called on every assessment and on a 1 s timer. Returns the decision records made now (a record with
        outcome PENDING asks the Session to run the model)."""
        out = [self.decide(trig, asmt, w, now) for trig in triggers.collect(self, asmt, w, now)]
        out += self._prepared_tick(asmt, w, now)
        return out

    def decide(self, trigger: str, asmt: dict, w, now: float) -> dict:
        phase = asmt["phase"]
        rec = self._record(trigger, asmt, now)
        gap = schedule.after_trigger(self, phase, trigger, now)
        rec["next_checkin_in_s"] = round(self.next_checkin - now) if gap else None
        if trigger in ("standdown_start", "standdown_end"):
            rec.update(outcome="HOLD", decided_by="policy",
                       reason=(decisions.standdown_reason(asmt) if trigger == "standdown_start"
                               else "stand-down over: normal evaluation resumes at the next check-in"),
                       waiting_for="next check-in")
        elif asmt.get("data_age_s") is None or asmt["data_age_s"] > 30:
            rec.update(outcome="HOLD", decided_by="policy", reason="no fresh situation report from the mission",
                       waiting_for="fresh data")
        elif not self.mind:
            rec.update(outcome="HOLD", decided_by="policy", reason="no_model_yet (P3a): the model is added in P3b",
                       waiting_for="P3b")
        elif self.in_flight is not None:
            rec.update(outcome="HOLD", decided_by="policy", reason=f"a model call is already working ({self.in_flight})",
                       waiting_for="that call")
        elif now - self.last_call < self.d["min_spacing_s"]:
            rec.update(outcome="HOLD", decided_by="policy", reason=f"last model call under {self.d['min_spacing_s']} s ago",
                       waiting_for="next check-in")
        else:
            self.last_call = now
            self.in_flight = rec["id"]
            rec.update(outcome="PENDING", decided_by="mind", reason="asking the model")
            return rec                                   # not final: `finish` completes it
        return self._done(rec)

    def finish(self, rec: dict, result: dict, asmt: dict, w, now: float) -> dict:
        """Apply the model's answer to a PENDING record. Every intent is checked against the vetoes NOW."""
        self.in_flight = None
        rec = dict(rec)
        rec["model"] = {k: result.get(k) for k in ("latency_s", "cost_usd", "queries")}
        rec["answered_after_s"] = round(now - rec["t"], 1)
        if result.get("decided_by") != "mind":
            rec.update(outcome="HOLD", decided_by="policy", reason=result.get("reason", "mind_unavailable"),
                       waiting_for="next check-in")
            return self._done(rec)
        f = result["final"]
        self.last_read = f["read"]
        rec["read"] = f["read"]
        phase = asmt["phase"]
        checked = []
        on_request = rec["trigger"] in ("request_vehicle_field", "request_other")
        for it in f["intents"]:
            r = self._resolve(it, w, on_request)
            r["vetoes"] = self.check(r, asmt, w, now)
            checked.append(r)
        allowed = [r for r in checked if not r["vetoes"]]
        if f["decision"] == "ACT" and allowed:
            rec.update(outcome="ACT", decided_by="mind", intents=checked,
                       reason="; ".join(str(r.get("purpose") or r.get("verb")) for r in allowed),
                       expectation=[r.get("expect") for r in allowed], result="shadow: not executed")
            if any(r.get("verb") in PERCEIVABLE and not (r.get("reply") or r.get("on_request")) for r in allowed):
                budgets.spend_change(self, now)          # a real change would use the window budget
        elif f["decision"] == "ACT":
            rec.update(outcome="HOLD", decided_by="mind, vetoed by desk", intents=checked,
                       reason="vetoed: " + "; ".join(v["reason"] for r in checked for v in r["vetoes"]),
                       waiting_for="the vetoes to lift")
        else:
            h = f["hold"]
            rec.update(outcome="HOLD", decided_by="mind", reason=str(h.get("reason") or "")[:300],
                       waiting_for=str(h.get("waiting_for") or "")[:200])
            schedule.after_hold(self, phase, h, now)
        rec["next_checkin_in_s"] = round(self.next_checkin - now) if self.d["checkin_s"].get(phase) else None
        stored = prepared.store(self, rec, f["prepared"], now)
        if stored:
            rec["prepared"] = stored
        if f.get("standdown"):
            rec["standdown_declared"] = f["standdown"]
        return self._done(rec)

    # ------------------------------------------------------------------ prepared moves
    def _trigger_true(self, trig: dict, asmt: dict, w, now: float) -> bool:
        return prepared.trigger_true(self, trig, asmt, w, now)

    def _prepared_tick(self, asmt: dict, w, now: float) -> list:
        return prepared.tick(self, asmt, w, now)

    # ------------------------------------------------------------------ chat addressed to HQ or Zeus
    def on_interpretation(self, line: dict, interp: dict, asmt: dict, w, now: float):
        """A decision record when the line is addressed to HQ or Zeus with enough confidence; None otherwise."""
        return requests.on_interpretation(self, line, interp, asmt, w, now)


# V020P names, for the moved tests
_prep_key = prepared.prep_key
_standdown_reason = decisions.standdown_reason
