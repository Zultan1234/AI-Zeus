"""V026 DIVERSIONS ON EVERY JOURNEY - armed per leg, so they can't be missed whatever road the players take.

V025 waited for "travelling, far from HQ, far from the objective, no contact, 60 % dice" - the drive to the van took
90 s, the window was ~30 s and nothing happened. Now:
* every journey (to the next task, and home at the end) longer than `min_leg_m` is a LEG; when a task becomes current
  the leg is measured from where the players are then;
* the diversion fires when the nearest player has covered about half the leg - a line across ALL roads, so a different
  road can't skip it - and it is put on the road AHEAD of that player, out of sight, no further than they can reach
  before the objective (V013's cards, the bomber, the plan's own diversion text first);
* a long leg (>= 2.8 km) gets two (at 35 % and 70 %); contact just delays it; within 700 m of the task it is dropped.
"""
from __future__ import annotations

import math
import time

from zeus5.runtime import cprint
from zeus25 import travel25


class Leg:
    def __init__(self, oid, start, target, n):
        self.oid, self.start, self.target = oid, list(start[:2]), list(target[:2])
        self.len = math.dist(self.start, self.target)
        fr = [0.5] if n == 1 else [0.35, 0.7]
        self.marks = [self.len * (1 - f) for f in fr]          # remaining distance at which each one fires
        self.fired = 0
        self.dropped = 0

    def due(self, rem) -> bool:
        i = self.fired + self.dropped
        return i < len(self.marks) and rem <= self.marks[i]


class Diversions26(travel25.Diversions):
    def __init__(self, ctx, cfg, log=None):
        super().__init__(ctx, cfg, log)
        c = cfg.get("v026") or {}
        self.min_leg = float(c.get("min_leg_m", 1100))
        self.two_from = float(c.get("two_per_leg_m", 2800))
        self.legs: dict = {}
        self.leg: Leg | None = None
        self.max_ahead = 900.0
        self.hist: dict = {}            # player -> [(t, rem)]

    # ------------------------------------------------------------------ legs
    def _players(self):
        st = self.ctx.get("state")
        return [p for p in (st.players() if st is not None else []) if p.get("pos") and p.get("alive", True)]

    def _leg_target(self, ctl, cur):
        objs = ctl.store.objectives(cur["id"])
        act = [o for o in objs if o["status"] == "active" and not o.get("optional")] or [o for o in objs if o["status"] == "active"]
        if act:
            p = ((act[0].get("site") or {}).get("pos") or [])[:2]
            return act[0]["id"], p
        main = [o for o in objs if not o.get("optional")]
        if main and all(o["status"] in ("done", "failed") for o in main):
            try:
                return "HOME", list(self.ctx["state"].resolve("HQ")[:2])
            except Exception:                              # noqa: BLE001
                return None, None
        return None, None

    def current_leg(self):
        ctl, cur = self._ctl_op()
        if not cur or cur.get("state") != "ACTIVE":
            if self.op_id is not None:
                self._clear_marks()
            self.op_id, self.leg, self.legs = None, None, {}
            return None
        if cur["id"] != self.op_id:
            self.reset(cur["id"])
            self.legs, self.leg = {}, None
        oid, tgt = self._leg_target(ctl, cur)
        if not oid or not tgt:
            return None
        if oid not in self.legs:
            pls = self._players()
            if not pls:
                return None
            start = min((p["pos"][:2] for p in pls), key=lambda q: -math.dist(q, tgt))     # the one furthest back
            n = 2 if math.dist(start, tgt) >= self.two_from else 1
            leg = Leg(oid, start, tgt, n)
            self.legs[oid] = leg
            if leg.len >= self.min_leg:
                cprint("op", f"V026 journey to {oid}: {int(leg.len)} m - {len(leg.marks)} diversion(s) armed at "
                             + ", ".join(f"{int(m)} m out" for m in leg.marks))
        self.leg = self.legs[oid]
        self.leg.target = tgt
        return self.leg

    def approaching(self, name, rem, now) -> bool:
        h = [x for x in self.hist.get(name, []) if now - x[0] <= 30] + [(now, rem)]
        self.hist[name] = h
        old = [x for x in h if now - x[0] >= 8]
        return bool(old) and old[0][1] - rem >= 40

    # ------------------------------------------------------------------ the tick
    def due(self, now=None) -> tuple:
        now = now or time.time()
        leg = self.current_leg()
        if leg is None:
            return False, "no journey"
        if leg.len < self.min_leg:
            return False, "short journey"
        pls = self._players()
        if not pls:
            return False, "no players"
        lead = min(pls, key=lambda p: math.dist(p["pos"][:2], leg.target))
        rem = math.dist(lead["pos"][:2], leg.target)
        moving = self.approaching(lead.get("name"), rem, now)
        if not leg.due(rem):
            return False, "not yet half way"
        if rem < 700:
            leg.dropped += 1
            cprint("hb", f"V026 diversion on the way to {leg.oid} dropped: they are already {int(rem)} m from it")
            return False, "too close to the task"
        if not moving:
            return False, "not moving towards it"
        v = self.view()
        if v.get("contact"):
            return False, "contact"
        self.max_ahead = max(250.0, min(900.0, rem - 450))
        self.lead = lead.get("name")
        return True, ""

    def _ahead_road(self, name, dist):
        return super()._ahead_road(getattr(self, "lead", None) or name, min(float(dist), self.max_ahead))

    def owed(self) -> int:
        return 99                                            # per leg now, not per operation

    def tick(self, now=None):
        now = now or time.time()
        if self.played:
            pls = self._players()
            self._clear_marks(lambda p: now - p["t"] > 600 or (p.get("pos") and any(math.dist(q["pos"][:2], p["pos"][:2]) < 90 for q in pls)))
        ok, _why = self.due(now)
        if not ok:
            return None
        v = self.view()
        if not v.get("sits"):
            return None
        lead = next((s for s in v["sits"] if s.get("player") == getattr(self, "lead", None)), None)
        if lead is not None:                                 # the cards pick a random player; make it the lead one
            v = dict(v, driving=[s for s in v.get("driving") or [] if s.get("player") == lead.get("player")] or v.get("driving"),
                     sits=[lead], flying=[], contact=[])
        before = len(self.played)
        card = self._play_now(v, now)                         # no dice: the leg decides
        if len(self.played) > before and self.leg is not None:
            self.leg.fired += 1
        return card

    def _play_now(self, v, now):
        """travel25.Diversions.tick without its own timing checks."""
        import re  # noqa: PLC0415
        card, ev = self.next_card(v)
        if not card:
            return None
        self.trip = {"id": self.trip["id"] + 1, "start": now - 60, "last_seen": now, "kind": "car" if v.get("driving") else "foot",
                     "twisted": False}
        ok, text, line = self.play_bomber(v) if card == "bomber" else self.play(card, v)
        if not ok and card != "livestock":
            ok, text, line = self.play("livestock" if not v.get("driving") else "stranded_civilian", v)
            card = "livestock" if not v.get("driving") else "stranded_civilian"
        if not ok:
            cprint("hb", f"V026 diversion {card}: not possible here - {text} (tries again in a few seconds)")
            return None
        pos = None
        m = re.search(r"\[(\d+(?:\.\d+)?),\s*(\d+(?:\.\d+)?)", text)
        if m:
            pos = [float(m.group(1)), float(m.group(2))]
        rec = {"t": time.time(), "card": card, "text": text, "eid": (ev or {}).get("id"), "pos": pos, "marker": ""}
        if pos and __import__("random").random() < self.qmarks:
            rec["marker"] = self._mark(pos)
        self.played.append(rec)
        self.used.append(card)
        cprint("op", f"V026 diversion on the way to {self.leg.oid if self.leg else '?'}: {card} - {text}"
                     + (" ('?' on the map)" if rec["marker"] else ""))
        runner = (self.ctx.get("v022") or {}).get("events")
        if ev is not None and runner is not None:
            try:
                runner.mark(ev["id"], f"played on the way as {card}: {text[:160]}", True)
            except Exception:                               # noqa: BLE001
                pass
        d = self.ctx.get("director")
        if d is not None:
            plan_txt = (f" The plan's diversion {ev['id']}: \"{str(ev.get('what'))[:240]}\" - dress it to match (brief_npc: name, "
                        f"persona, what he knows/wants), but do NOT move or rebuild it.") if ev else ""
            d.push_internal(f"DIVERSION on the way ({card}): {text}. It is REAL in the game, ahead of the players and out of "
                            f"sight.{plan_txt} Do not announce it; let them find it. Hold unless something needs a line.")
        return card

    def run(self):
        while not self._stop.is_set():
            self._stop.wait(3)
            try:
                st = self.ctx.get("state")
                if st is None or st.ready():
                    self.tick()
            except Exception as e:                          # noqa: BLE001
                self.log("warn", f"V026 diversions: {e}")
