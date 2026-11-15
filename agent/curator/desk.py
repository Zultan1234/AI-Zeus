"""Desk (handoff 4 and 5.2): triggers, check-in schedule, vetoes, budgets, prepared moves and decision records.

The Desk only DECIDES. It has no way to send anything: there is no action component in the prototype yet, and the
structural tests (AT-9) keep it that way until P4. In P3 every outcome is recorded as what Zeus WOULD do.

Flow with a model (P3b): a trigger makes a PENDING record; the Session runs the model in the background (one call in
flight); `finish` applies the answer: every intent is resolved to a position by Python and checked against the
vetoes NOW; vetoed intents are recorded with their reason; prepared moves are stored (at most two) and re-checked
when their trigger fires. Without a model (P3a) each check-in is HOLD `no_model_yet`.
"""
from __future__ import annotations

from curator.brief import intel_sources, resolve_dest, toward_players
from curator.world import World, dist

VETOES = {
    1: "no hostile order toward the players during recovery",
    2: "nothing above rung 1 during stand-down",
    3: "no unsolicited line during contact",
    4: "at most one perceivable GM-initiated change per window",
    5: "no world action while the heartbeat is stale or the loop-switch report is not as expected",
    6: "nothing created where a player could see it or within the minimum distance",
    7: "intel from a source this operation does not allow (e.g. drone reports while players fly their own drone)",
}
PERCEIVABLE = ("move_group", "rest_group", "spawn_vehicle", "speak", "release_intel")



def _prep_key(intent: dict):
    """Two prepared moves are 'the same' when they use the same verb on the same group (or are both intel)."""
    intent = intent if isinstance(intent, dict) else {}
    return (intent.get("verb"), intent.get("group"))


def _standdown_reason(asmt: dict) -> str:
    sd = asmt.get("standdown") or {}
    src, ev = sd.get("source"), sd.get("evidence") or ""
    if src == "host marker":
        return "host marked /fun: stand down"
    if src == "mind":
        return f"the model asked to stand down: {ev}"
    return f"players look like they are having fun ({ev}): stand down" if ev else "players look like they are having fun: stand down"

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
        b = asmt["belief"]
        out = []
        if b.get("recovery", 0) > 0:
            out.append(1)
        if asmt.get("standdown"):
            out.append(2)
        if b.get("contact", 0) > 0:
            out.append(3)
        if self.last_perceivable is not None and now - self.last_perceivable < self.d["perceivable_window_s"]:
            out.append(4)
        if self.control is not None:
            v = self.control.verdict(now)[0]
            if not v.startswith("ISOLATED"):
                out.append(5)
        return out

    def check(self, intent: dict, asmt: dict, w: World, now: float) -> list:
        """The veto and feasibility report for a draft intent (also the read-only `check` query). Executes nothing."""
        reasons = []
        act = self.active_vetoes(asmt, now)
        verb = intent.get("verb")
        rung = int(intent.get("rung") or 1)
        perceivable = bool(intent.get("perceivable", verb in PERCEIVABLE))
        asked = bool(intent.get("reply") or intent.get("on_request"))   # answers a player's own request
        if 1 in act and verb == "move_group" and intent.get("toward_players"):
            reasons.append((1, VETOES[1]))
        if 2 in act and rung > 1 and not asked:
            reasons.append((2, VETOES[2]))
        if 3 in act and verb in ("speak", "release_intel") and not intent.get("reply"):
            reasons.append((3, VETOES[3]))
        if 4 in act and perceivable and not asked:
            reasons.append((4, VETOES[4]))
        if 5 in act and verb in ("move_group", "rest_group", "spawn_vehicle"):
            reasons.append((5, VETOES[5]))
        if verb == "release_intel" and str(intent.get("source") or "") not in intel_sources(self.cfg, w):
            reasons.append((7, VETOES[7]))
        if verb == "spawn_vehicle" and intent.get("at") != "motor_pool" and not intent.get("on_request"):
            reasons.append((0, "a vehicle is only created when a player asked for one (this build)"))
        if verb == "spawn_vehicle":
            pos = intent.get("pos")
            if pos is None or any(dist(p["pos"], pos) < self.d["min_create_dist_m"] for p in w.alive_players()):
                reasons.append((6, VETOES[6]))
        if verb in ("move_group", "rest_group"):
            g = next((g for g in w.enemies() if str(intent.get("group", "")).lower()
                      in (str(g.get("name", "")).lower(), str(g.get("id", "")).lower())), None)
            if g is None:
                reasons.append((0, f"no living enemy group {intent.get('group')!r}"))
            elif "pos" not in intent:
                reasons.append((0, "destination could not be resolved"))
        return [{"veto": n, "reason": r} for n, r in reasons]

    def _resolve(self, intent: dict, w: World, on_request: bool = False) -> dict:
        it = dict(intent)
        if it.get("verb") == "spawn_vehicle":
            it["on_request"] = on_request
            pos = w.resolve(it.get("near"))
            if pos is not None:
                it["pos"] = pos
            it["destination"] = w.describe(pos) if pos is not None else f"unknown place {it.get('near')!r}"
        if it.get("verb") == "speak" and on_request:
            it["reply"] = True
        if it.get("verb") in ("move_group", "rest_group"):
            pos, where = resolve_dest(it, w)
            if pos is not None:
                it["pos"] = pos
            it["destination"] = where
            it["toward_players"] = toward_players(it, w)
        return it

    # ------------------------------------------------------------------ records
    def _record(self, trigger: str, asmt: dict, now: float) -> dict:
        self.n += 1
        return {"id": f"D{self.n}", "trigger": trigger, "t": now, "phase": asmt["phase"], "belief": asmt["belief"],
                "features": asmt["features"], "standdown": asmt.get("standdown"), "drought": asmt.get("drought"),
                "vetoes": self.active_vetoes(asmt, now), "shadow": True}

    def _done(self, rec: dict) -> dict:
        self.decisions.append(rec)
        return rec

    # ------------------------------------------------------------------ triggers and decisions
    def tick(self, asmt: dict, w: World, now: float) -> list:
        """Called on every assessment and on a 1 s timer. Returns the decision records made now (a record with
        outcome PENDING asks the Session to run the model)."""
        out = []
        phase = asmt["phase"]
        triggers = []
        c = w.players_centre()
        if c:
            self.centres = [x for x in self.centres if now - x[0] <= 90] + [(now, c)]
        if phase != self.last_phase:
            if phase == "unknown" and self.last_phase not in (None, "unknown"):
                triggers.append("no_data")             # Zeus lost sight of the game: record it once
            if self.last_phase == "contact":
                self.recovery_checkin_due = now + self.d["recovery_checkin_after_s"]
            if phase in self.d["checkin_s"]:
                self.next_checkin = min(self.next_checkin, now + self.d["checkin_s"][phase]) \
                    if self.last_phase in self.d["checkin_s"] else now + self.d["checkin_s"][phase]
            self.last_phase = phase
        sd = asmt.get("standdown")
        if bool(sd) != bool(self.last_standdown):
            triggers.append("standdown_start" if sd else "standdown_end")
            self.last_standdown = sd
        if asmt.get("drought") and not self.last_drought:
            triggers.append("drought")
        self.last_drought = bool(asmt.get("drought"))
        if asmt["features"]["casualties_5min"] >= self.d["urgent_casualties"]:
            cas_recent = [e for e in w.events_since(now - self.d["urgent_window_s"], ("killed",))
                          if str(e[2].get("name")) in w.player_names()]
            if len(cas_recent) >= self.d["urgent_casualties"] and now - self.urgent_seen > self.d["urgent_window_s"]:
                triggers.append("urgent_casualties")
                self.urgent_seen = now
        if phase == "contact":
            pass                                         # no scheduled check-ins in contact (handoff 8)
        elif self.recovery_checkin_due is not None and now >= self.recovery_checkin_due:
            triggers.append("checkin_after_contact")
            self.recovery_checkin_due = None
        elif phase in self.d["checkin_s"] and now >= self.next_checkin:
            triggers.append("checkin")
        for trig in triggers:
            out.append(self.decide(trig, asmt, w, now))
        out += self._prepared_tick(asmt, w, now)
        return out

    def decide(self, trigger: str, asmt: dict, w: World, now: float) -> dict:
        phase = asmt["phase"]
        rec = self._record(trigger, asmt, now)
        gap = self.d["checkin_s"].get(phase)
        if gap and trigger in ("checkin", "checkin_after_contact", "drought", "standdown_end"):
            self.next_checkin = now + gap                # provisional; the model's answer may change it
        rec["next_checkin_in_s"] = round(self.next_checkin - now) if gap else None
        if trigger in ("standdown_start", "standdown_end"):
            rec.update(outcome="HOLD", decided_by="policy",
                       reason=(_standdown_reason(asmt) if trigger == "standdown_start"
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

    def finish(self, rec: dict, result: dict, asmt: dict, w: World, now: float) -> dict:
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
        on_request = rec["trigger"] == "request_vehicle_field"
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
                self.last_perceivable = now              # a real change would use the window budget
        elif f["decision"] == "ACT":
            rec.update(outcome="HOLD", decided_by="mind, vetoed by desk", intents=checked,
                       reason="vetoed: " + "; ".join(v["reason"] for r in checked for v in r["vetoes"]),
                       waiting_for="the vetoes to lift")
        else:
            h = f["hold"]
            rec.update(outcome="HOLD", decided_by="mind", reason=str(h.get("reason") or "")[:300],
                       waiting_for=str(h.get("waiting_for") or "")[:200])
            gap = self.d["checkin_s"].get(phase)
            if gap:
                try:
                    want = float(h.get("next_look_s") or gap)
                except (TypeError, ValueError):
                    want = gap
                cap = self.d["max_gap_after_hold_s"].get(phase, gap)
                self.next_checkin = now + min(max(30.0, want), cap)
        rec["next_checkin_in_s"] = round(self.next_checkin - now) if self.d["checkin_s"].get(phase) else None
        stored = []
        for p in f["prepared"]:
            same = [q for q in self.prepared if _prep_key(q["intent"]) == _prep_key(p.get("intent") or {})]
            if len(self.prepared) - len(same) >= self.d["prepared_max"]:
                break
            try:
                exp = min(float(p.get("expiry_s") or 0) or self.d["prepared_max_expiry_s"], self.d["prepared_max_expiry_s"])
            except (TypeError, ValueError):
                exp = self.d["prepared_max_expiry_s"]
            entry = {"intent": p["intent"], "trigger": p["trigger"], "expires": now + exp, "by": rec["id"],
                     "blocked_logged": False}
            same = [q for q in self.prepared if _prep_key(q["intent"]) == _prep_key(p["intent"])]
            for q in same:                       # found in game: D3 and D7 armed the same E2 move twice
                self.prepared.remove(q)
            if same:
                rec.setdefault("prepared_replaced", []).extend(q["by"] for q in same)
            self.prepared.append(entry)
            stored.append({"intent": p["intent"], "trigger": p["trigger"], "expiry_s": exp})
        if stored:
            rec["prepared"] = stored
        if f.get("standdown"):
            rec["standdown_declared"] = f["standdown"]
        return self._done(rec)

    # ------------------------------------------------------------------ prepared moves (handoff 5.2)
    def _trigger_true(self, trig: dict, asmt: dict, w: World, now: float) -> bool:
        ty = trig.get("type")
        try:
            if ty == "quiet_for":
                return asmt["features"]["since_event_s"] >= float(trig.get("s") or 0)
            if ty == "phase_is":
                return asmt["phase"] == trig.get("phase")
            if ty in ("players_within", "players_left"):
                pos = w.resolve(trig.get("place"))
                if pos is None:
                    return False
                inside = any(dist(p["pos"], pos) <= float(trig.get("m") or 500) for p in w.alive_players())
                return inside if ty == "players_within" else not inside
            if ty == "players_heading_toward":
                pos = w.resolve(trig.get("place"))
                if pos is None or len(self.centres) < 2:
                    return False
                old = next((c for t, c in self.centres if now - t >= 45), None)
                return old is not None and dist(old, pos) - dist(self.centres[-1][1], pos) >= 100
        except (TypeError, ValueError, KeyError):
            return False
        return False

    def _prepared_tick(self, asmt: dict, w: World, now: float) -> list:
        out = []
        for p in list(self.prepared):
            if now >= p["expires"]:
                self.prepared.remove(p)
                rec = self._record("prepared_expired", asmt, now)
                rec.update(outcome="HOLD", decided_by="policy", reason=f"prepared move from {p['by']} expired unused",
                           intent=p["intent"])
                out.append(self._done(rec))
                continue
            if not self._trigger_true(p["trigger"], asmt, w, now):
                continue
            if asmt.get("standdown"):
                if not p["blocked_logged"]:
                    p["blocked_logged"] = True
                    rec = self._record("prepared_blocked", asmt, now)
                    rec.update(outcome="HOLD", decided_by="policy", intent=p["intent"],
                               reason=f"prepared move from {p['by']} not granted: stand-down")
                    out.append(self._done(rec))
                continue
            self.prepared.remove(p)
            r = self._resolve(p["intent"], w)
            r["vetoes"] = self.check(r, asmt, w, now)
            rec = self._record("prepared_fired", asmt, now)
            if r["vetoes"]:
                rec.update(outcome="HOLD", decided_by=f"mind, prepared at {p['by']}; vetoed by desk", intents=[r],
                           reason="not granted: " + "; ".join(v["reason"] for v in r["vetoes"]))
            else:
                rec.update(outcome="ACT", decided_by=f"mind, prepared at {p['by']}", intents=[r],
                           reason=str(r.get("purpose") or r.get("verb")), expectation=[r.get("expect")],
                           result="shadow: not executed")
                if r.get("verb") in PERCEIVABLE:
                    self.last_perceivable = now
            out.append(self._done(rec))
        return out

    # ------------------------------------------------------------------ chat addressed to HQ or Zeus (handoff 5.4/5.5)
    def on_interpretation(self, line: dict, interp: dict, asmt: dict, w: World, now: float):
        """A decision record when the line is addressed to HQ or Zeus with enough confidence; None otherwise."""
        if interp.get("error"):
            return None
        a = interp.get("addressee")
        if a not in ("hq", "zeus"):
            return None
        rec = self._record(f"addressed_{a}", asmt, now)
        rec.update(line={"who": line.get("who"), "text": line.get("text"), "channel": line.get("channel")},
                   interpretation={k: interp.get(k) for k in ("act", "topic", "about", "request_kind", "mood", "confidence")})
        if (interp.get("confidence") or 0) < self.cfg["mind"]["interpret_confidence"]:
            rec.update(outcome="HOLD", decided_by="policy",
                       reason=f"interpretation confidence {interp.get('confidence')} below "
                              f"{self.cfg['mind']['interpret_confidence']}: nothing is said")
            return self._done(rec)
        if interp.get("act") == "request":
            kind = interp.get("request_kind")
            if kind == "vehicle" and asmt["phase"] == "staging":
                intents = [{"verb": "spawn_vehicle", "at": "motor_pool", "purpose": "requested vehicle"},
                           {"verb": "speak", "voice": "zeus", "reply": True, "purpose": "say where it is, after it exists"}]
                rec.update(outcome="ACT", decided_by="policy (request rule)", intents=intents,
                           reason="vehicle requested at base: spawn at the motor pool, then say where it is",
                           result="shadow: not executed")
            elif kind == "vehicle" and self.mind and self.in_flight is None:
                # owner 2026-11-15: not black or white; the model weighs the need (e.g. their transport was destroyed)
                self.in_flight = rec["id"]
                self.last_call = now
                rec["trigger"] = "request_vehicle_field"
                rec.update(outcome="PENDING", decided_by="mind", reason="vehicle requested away from base: asking the model")
                return rec                               # not final: `finish` completes it
            elif kind == "vehicle":
                rec.update(outcome="SPEAK", decided_by="policy (request rule)",
                           intents=[{"verb": "speak", "voice": "zeus", "reply": True,
                                     "purpose": "short no: not possible right now (no unasked alternatives)"}],
                           reason="vehicle requested away from base while the model is busy or off: a short no",
                           result="shadow: not said")
            else:
                rec.update(outcome="SPEAK", decided_by="policy (request rule)",
                           intents=[{"verb": "speak", "voice": "zeus", "reply": True,
                                     "purpose": "cannot do that in this build"}],
                           reason=f"request '{kind}' is not available in this build", result="shadow: not said")
            return self._done(rec)
        if a == "hq":
            rec.update(outcome="SPEAK", decided_by="policy (reply rule)",
                       intents=[{"verb": "speak", "voice": "hq", "reply": True, "answers": interp.get("topic"),
                                 "about": interp.get("about")}],
                       reason=f"answer HQ {interp.get('act')} about {interp.get('topic')} from HQ's knowledge (P4)",
                       result="shadow: not said")
        else:
            rec.update(outcome="SPEAK", decided_by="policy (reply rule)",
                       intents=[{"verb": "speak", "voice": "zeus", "reply": True, "answers": interp.get("act")}],
                       reason=f"one out-of-character reply to a {interp.get('act')} (P4 writes it)",
                       result="shadow: not said")
        return self._done(rec)
