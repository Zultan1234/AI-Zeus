"""V022: planned events and twists fall due during the operation; the brain carries them out.

The runner never acts itself. When an event's trigger holds, it hands the brain one internal item:
"PLANNED EVENT E3 (twist) is due now: <what>. Telegraph: ... HQ may learn: ...". The brain does it with its tools,
or decides it does not fit the moment and says why (then the event is retried later, at most twice).

Triggers (a plan event's "when"; all keys given must hold):
  after_min: N           minutes since the operation went live
  objective_done: "O2"   that objective is done
  players_near: "Kavala" a player within radius_m (default 400) of that place (town name, HQ, grid, [x,y])
  quiet_min: N           no contact and no planned event for N minutes
  after_contact: true    a fight just ended (contact -> calm)
  players_at_base: true  a player back within 300 m of HQ
  manual: true           only when the brain or the operator fires it (/event E3)
At most one planned event every `gap_s` (default 240 s), never two in the same minute, none during contact unless the
event is kind "pressure"/"endgame" with fire_in_contact: true.
"""
from __future__ import annotations

import math
import time


def _dist(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


class EventRunner:
    def __init__(self, plan, state, push, objectives=lambda: {}, clock=time.time, gap_s: float = 240.0, log=None):
        """plan: opfile.Plan; state: V020 WorldState (players(), resolve(), snapshot()); push(text): brain item;
        objectives(): {"O1": "done"|"active"|...}."""
        self.plan, self.state, self.push, self.objectives = plan, state, push, objectives
        self.clock, self.gap_s = clock, float(gap_s)
        self.log = log or (lambda k, t: None)
        self.live_at = None
        self.last_fired = 0.0
        self.last_contact = 0.0
        self.contact = False
        self.contact_ended_at = 0.0
        self._pos_cache: dict = {}

    def start(self):
        self.live_at = self.clock()
        self.last_fired = self.live_at
        self.plan.reset_run()

    def stop(self):
        self.live_at = None

    @property
    def running(self) -> bool:
        return self.live_at is not None

    # ------------------------------------------------------------------ inputs
    def _in_contact(self) -> bool:
        try:
            t = (self.state.snapshot() or {}).get("tension") or {}
        except Exception:                                   # noqa: BLE001
            return False
        return bool(t.get("closeHostiles") or t.get("veryClose") or str(t.get("contactBearing") or "none") != "none"
                    or str(t.get("label") or "calm") not in ("calm", "quiet", ""))

    def _pos(self, place):
        if isinstance(place, (list, tuple)) and len(place) >= 2:
            return place
        key = str(place)
        if key not in self._pos_cache:
            try:
                self._pos_cache[key] = self.state.resolve(key, 0, 0)
            except Exception:                               # noqa: BLE001
                self._pos_cache[key] = None
        return self._pos_cache[key]

    def _players(self) -> list:
        try:
            return [p for p in self.state.players() if p.get("alive", True) and p.get("pos")]
        except Exception:                                   # noqa: BLE001
            return []

    # ------------------------------------------------------------------ the check
    def holds(self, e: dict, now: float) -> tuple[bool, str]:
        w = e.get("when") or {}
        if not isinstance(w, dict) or w.get("manual"):
            return False, "manual"
        mins = (now - self.live_at) / 60.0
        if "after_min" in w and mins < float(w["after_min"]):
            return False, "too early"
        if "objective_done" in w and (self.objectives() or {}).get(str(w["objective_done"])) != "done":
            return False, f"{w['objective_done']} not done"
        if "players_near" in w:
            p = self._pos(w["players_near"])
            r = float(w.get("radius_m") or 400)
            if p is None or not any(_dist(pl["pos"], p) <= r for pl in self._players()):
                return False, "players not near"
        if "quiet_min" in w:
            q = (now - max(self.last_contact, self.last_fired)) / 60.0
            if self.contact or q < float(w["quiet_min"]):
                return False, "not quiet long enough"
        if w.get("after_contact") and not (self.contact_ended_at and now - self.contact_ended_at < 180):
            return False, "no fight just ended"
        if w.get("players_at_base"):
            hq = self._pos("HQ")
            if hq is None or not any(_dist(pl["pos"], hq) <= 300 for pl in self._players()):
                return False, "nobody at base"
        return True, ""

    def tick(self):
        if self.live_at is None:
            return None
        now = self.clock()
        c = self._in_contact()
        if c:
            self.last_contact = now
        elif self.contact:
            self.contact_ended_at = now
        self.contact = c
        if now - self.last_fired < self.gap_s:
            return None
        for e in self.plan.events:
            if e.get("done") or int(e.get("tries", 0)) >= 3:
                continue
            if self.contact and not e.get("fire_in_contact"):
                continue
            ok, _why = self.holds(e, now)
            if ok:
                return self.fire(e, now)
        return None

    def fire(self, e: dict, now: float | None = None, by: str = "trigger"):
        now = self.clock() if now is None else now
        e["tries"] = int(e.get("tries", 0)) + 1
        e["fired_at"] = time.strftime("%H:%M:%S")
        self.last_fired = now
        text = (f"PLANNED EVENT {e.get('id')} ({e.get('kind', 'event')}) is due now ({by}): {e.get('what')}\n"
                f"Telegraph first if it can hurt them unseen: {e.get('telegraph') or 'n/a'}\n"
                f"What HQ may learn and say about it: {e.get('hq_learns') or 'nothing - HQ does not know'}\n"
                + (f"Map: {'ONE question mark only (mark purpose=unknown, no label)' if e.get('marker') == 'question' else 'NO marker - it just happens'}.\n"
                   if e.get("kind") == "diversion" else "")
                + f"Carry it out now with your tools, out of the players' sight, fitting where they actually are. Then "
                f"call event_done with id {e.get('id')} and what you did (or why it does not fit right now).")
        self.log("op", f"event {e.get('id')} due ({by}): {str(e.get('what'))[:100]}")
        self.push(text)
        return e

    def mark(self, eid: str, result: str, done: bool = True) -> str:
        for e in self.plan.events:
            if str(e.get("id")) == str(eid):
                e["done"] = bool(done)
                e["result"] = str(result)[:300]
                return f"event {eid} {'done' if done else 'left for later'}: {result[:100]}"
        return f"NOT_FOUND: no planned event {eid}"

    def status(self) -> str:
        if self.live_at is None:
            return "events: not running"
        mins = (self.clock() - self.live_at) / 60.0
        rows = [f"{e.get('id')} {e.get('kind')} {'DONE' if e.get('done') else ('tried ' + str(e.get('tries')) if e.get('tries') else 'waiting')}"
                for e in self.plan.events]
        return f"events ({mins:.0f} min live{', CONTACT' if self.contact else ''}): " + "; ".join(rows)
