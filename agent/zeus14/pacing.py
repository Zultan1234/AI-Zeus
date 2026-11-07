"""V014 PACING: a human Zeus also knows when to leave the players alone.

Cheap signals, all from code: fighting and casualties in the last minutes (journal), how hurt / low on ammo the
players are (sitreps), time since the last intervention (twists, new enemies, escalations), whether they are busy
with something of their own (talking to people, driving around for fun, exploring), and whether the operation is
moving (task board). The result is one of:
  quiet  - recover / let them do their thing: no twists, no new pressure; "hold" is the right answer
  steady - normal
  push   - nothing has happened for a long while in an operation: a complication is welcome
Twists scale with it (quiet = none, push = more likely); the Director sees one line (PACING)."""
from __future__ import annotations

import time


class Pacing:
    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg
        c = cfg.get("pacing") or {}
        self.quiet_after_fight_s = float(c.get("quiet_after_fight_s", 150))
        self.push_after_min = float(c.get("push_after_min", 14))
        self.last_intervention = time.time()
        self.last_npc_chat = 0.0
        self._cache = (0.0, None)

    def intervened(self, what: str = ""):
        self.last_intervention = time.time()

    def npc_chat(self):
        self.last_npc_chat = time.time()

    def state(self, max_age=10) -> dict:
        now = time.time()
        if self._cache[1] is not None and now - self._cache[0] < max_age:
            return self._cache[1]
        why, mode = [], "steady"
        j = self.ctx.get("journal")
        recent_kills, player_hits = 0, 0
        last_fight = 0.0
        if j is not None:
            try:
                for e in j.recent(600, n=300):
                    t = e.get("t", 0)
                    kind = e.get("kind")
                    if kind in ("killed", "kill"):
                        recent_kills += 1 if now - t < 300 else 0
                        last_fight = max(last_fight, t)
                    elif kind in ("player_hit", "hit"):
                        player_hits += 1 if now - t < 300 else 0
                        last_fight = max(last_fight, t)
                    elif kind == "shots":
                        last_fight = max(last_fight, t)
            except Exception:  # noqa: BLE001
                pass
        eyes = self.ctx.get("eyes")
        hurt, contact = 0, 0
        try:
            sits = eyes.get() if eyes is not None else {}
            for s in (sits or {}).values():
                if (s.get("health") or 100) < 50:
                    hurt += 1
                if any(e.get("dist", 9999) < 300 for e in s.get("enemies") or []):
                    contact += 1
        except Exception:  # noqa: BLE001
            pass
        mem = self.ctx.get("memory")
        op = getattr(mem, "operation", None) if mem is not None else None
        idle_min = (now - self.last_intervention) / 60
        if contact:
            mode = "steady"
            why.append("players in contact - let the fight play out")
        elif last_fight and now - last_fight < self.quiet_after_fight_s:
            mode = "quiet"
            why.append(f"fight ended {int(now - last_fight)} s ago - recovery time")
        elif hurt:
            mode = "quiet"
            why.append(f"{hurt} player(s) badly hurt")
        elif now - self.last_npc_chat < 90:
            mode = "quiet"
            why.append("players are talking to people - don't interrupt")
        elif op and idle_min >= self.push_after_min:
            mode = "push"
            why.append(f"nothing has happened for {int(idle_min)} min in the operation")
        elif not op:
            mode = "quiet" if idle_min < 5 else "steady"
            why.append("no operation running - players are doing their own thing")
        if recent_kills >= 6:
            why.append(f"{recent_kills} kills in 5 min")
        res = {"mode": mode, "why": "; ".join(why) or "normal", "idle_min": round(idle_min, 1), "kills5": recent_kills, "hurt": hurt}
        self._cache = (now, res)
        return res

    def line(self) -> str:
        s = self.state()
        tip = {"quiet": "leave them alone - hold is the right answer unless they ask", "steady": "normal",
               "push": "a complication would be welcome (one, with a clear origin)"}[s["mode"]]
        return f"PACING: {s['mode']} - {s['why']} -> {tip}"

    def twist_factor(self) -> float:
        return {"quiet": 0.0, "steady": 1.0, "push": 1.6}[self.state()["mode"]]
