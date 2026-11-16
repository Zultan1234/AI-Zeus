"""Link health and modes (D1 §4).

normal  - heartbeats arrive
blind   - no AIZG_HB and no AIZP_STATUS for `link.blind_gap_s` (20 s): no new world intents, no queries
resync  - the heartbeat came back after blind, the epoch changed, or the agent just started: open actions are
          reconciled (gm.act.reconcile) before anything new is sent; `resync_done()` ends it

The epoch comes from AIZG_HB (the gate's own report) and AIZP_EPOCH / AIZP_STATUS (V020P's). The mission clock is
the last reported `time` plus the wall time since it was reported.
"""
from __future__ import annotations


class LinkHealth:
    def __init__(self, cfg: dict, clock):
        self.clock = clock
        self.gap = float((cfg.get("link") or {}).get("blind_gap_s", 20))
        self.last_gate_hb = None          # wall time of the last AIZG_HB
        self.last_status = None           # wall time of the last AIZP_STATUS
        self.epoch = None
        self.claim = ""
        self.in_flight = ""
        self.mission_t = None             # mission clock at last_t_wall
        self.last_t_wall = None
        self.mode = "resync"
        self.epoch_changes = 0
        self.hb_intervals: list = []      # seconds between gate heartbeats, the last 20 (self-test A3)
        self.hb_count = 0                 # heartbeats seen (a counter: the list above is capped)

    # ---------------------------------------------------------------- observations
    def on_gate_hb(self, data: dict):
        now = self.clock()
        if self.last_gate_hb is not None:
            self.hb_intervals = (self.hb_intervals + [round(now - self.last_gate_hb, 2)])[-20:]
        self.hb_count += 1
        self.last_gate_hb = now
        self._epoch(str(data.get("e") or ""))
        self.claim = str(data.get("c") or "")
        self.in_flight = str(data.get("f") or "")
        self._clock(data.get("t"), now)
        if self.mode == "blind":
            self.mode = "resync"

    def on_status(self, data: dict):
        now = self.clock()
        self.last_status = now
        if data.get("epoch"):
            self._epoch(str(data["epoch"]))
        if self.mode == "blind":
            self.mode = "resync"

    def on_epoch_line(self, epoch: str, t=None):
        self._epoch(epoch)
        if t is not None:
            self._clock(t, self.clock())

    def on_mission_time(self, t):
        self._clock(t, self.clock())

    def _clock(self, t, now):
        try:
            self.mission_t, self.last_t_wall = float(t), now
        except (TypeError, ValueError):
            pass

    def _epoch(self, e: str):
        if not e:
            return
        if self.epoch is not None and e != self.epoch:
            self.epoch_changes += 1
            self.mode = "resync"
            self.claim = ""
        self.epoch = e

    # ---------------------------------------------------------------- reads
    def mission_now(self):
        if self.mission_t is None:
            return None
        return self.mission_t + (self.clock() - self.last_t_wall)

    def heard_recently(self) -> bool:
        now = self.clock()
        last = max([x for x in (self.last_gate_hb, self.last_status) if x is not None], default=None)
        return last is not None and now - last <= self.gap

    def gate_alive(self) -> bool:
        return self.last_gate_hb is not None and self.clock() - self.last_gate_hb <= self.gap

    def step(self) -> str:
        if not self.heard_recently():
            if self.last_gate_hb is not None or self.last_status is not None:
                self.mode = "blind"
        return self.mode

    def resync_done(self):
        if self.mode == "resync" and self.heard_recently():
            self.mode = "normal"
