"""V014 twist deck: paced, not every drive.

* PACING quiet (recovering, talking to people, just after a fight, players hurt, no operation and nothing asked)
  -> no twists at all; push (an operation where nothing happened for a while) -> more likely.
* Travel twists: at most one per `travel_every_min` (default 15) instead of one per trip, and never on two trips in
  a row (V013 review: "a twist after every short drive becomes predictable").
* Twists have an origin the Director can explain (they are recorded in the operation record as facts)."""
from __future__ import annotations

import time

from zeus13.twists13 import TRAVEL_CHANCE, TwistDeck13


class TwistDeck14(TwistDeck13):
    def __init__(self, ctx, cfg, log=None):
        super().__init__(ctx, cfg, log)
        t = cfg.get("twists") or {}
        self.travel_every_min = float(t.get("travel_every_min", 15))
        self.last_travel_t = 0.0
        self.last_trip_twisted = False

    def _factor(self) -> float:
        p = self.ctx.get("pacing")
        try:
            return p.twist_factor() if p is not None else 1.0
        except Exception:  # noqa: BLE001
            return 1.0

    def travel_due(self, v, now=None) -> bool:
        now = now or time.time()
        f = self._factor()
        if f <= 0:
            self.update_trip(v, now)
            return False
        if now - self.last_travel_t < self.travel_every_min * 60:
            self.update_trip(v, now)
            return False
        prev_id = self.trip["id"]
        tr = self.update_trip(v, now)
        if tr["id"] != prev_id and self.last_trip_twisted:
            self.last_trip_twisted = False
            tr["twisted"] = True                          # this trip stays quiet: the last one had a twist
            return False
        rng = self.rng
        self.rng = lambda: rng() / max(f, 0.01)
        try:
            ok = super().travel_due(v, now)
        finally:
            self.rng = rng
        return ok

    def due(self, v, now=None) -> bool:
        if self._factor() <= 0:
            return False
        return super().due(v, now)

    def tick(self, now=None):
        card = super().tick(now)
        if card and self.trip.get("twisted"):
            self.last_travel_t = time.time()
            self.last_trip_twisted = True
        if card:
            rec = self.ctx.get("oprecord")
            if rec is not None and rec.active and self.history:
                rec.fact(f"twist: {self.history[-1][:160]}")
        return card


__all__ = ["TwistDeck14", "TRAVEL_CHANCE"]
