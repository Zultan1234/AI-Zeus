"""V012 COMMANDER: enemy groups near the players get PLAYS (the mission runs them; aizeus12_cmd.sqf).

Code decides every 10 s, $0, from what each group KNOWS (not where the players really are):
  * a sniper that knows where you are       -> sniper_relocate
  * a hidden group nobody knows about, close to the players' path -> ambush
  * a group that sees you, 150-600 m away   -> flank (sometimes) or bound
  * a group close to a player inside a building -> clear_building
  * a group that lost you (seen 30-300 s ago) -> hunt
  * heavy losses                            -> fall_back (the mission does that by itself)
Fairness: at most `max_attacking` groups attacking at once, a recovery window after a player is hit hard, garrisons
stay in their buildings until players are close, and `difficulty` (0..1) is how often the clever play is chosen.
"""
from __future__ import annotations

import random
import threading
import time

ATTACK_PLAYS = {"bound", "flank", "assault", "clear_building", "hunt"}


def choose(g: dict, sits: dict, rnd=random.random, difficulty=0.6, attacking=0, max_attacking=2, recovering=False) -> tuple:
    """-> (play, target, why) or (None, None, why). g = one entry of AIZ12_fnc_groupsBrief."""
    if g.get("inVehicle") or g.get("static"):
        return None, None, "vehicle/static"
    play = g.get("play") or ""
    if play and play not in ("hold",):
        return None, None, f"busy ({play})"
    alive, size0 = int(g.get("alive") or 0), int(g.get("size0") or g.get("alive") or 0)
    if alive == 0:
        return None, None, "dead"
    knows, ago, dist = bool(g.get("knows")), int(g.get("seenAgo") if g.get("seenAgo") is not None else -1), int(g.get("dist") or 9999)
    if g.get("sniper") and knows:
        return "sniper_relocate", "", "sniper with a target"
    if g.get("garrison") and dist > 60:
        return None, None, "garrison holds"
    if not knows and not g.get("combat") and g.get("hidden") and 120 < dist < 450 and play != "ambush" and rnd() < difficulty * 0.5:
        return "ambush", "", "hidden, players approaching"
    if recovering:
        return None, None, "players recovering"
    if knows and ago <= 30:
        if attacking >= max_attacking:
            return None, None, "enough groups attacking"
        indoor = [s for s in sits.values() if s.get("indoors") and _near(s, g)]
        if dist < 150 and indoor and alive >= 2:
            return "clear_building", f"player:{indoor[0].get('player')}", "players inside a building"
        if 150 <= dist <= 600 and alive >= 3:
            if rnd() < difficulty:
                return ("flank" if rnd() < 0.5 else "bound"), "", "in contact at range"
        return None, None, "plain fight"
    if knows and 30 < ago <= 300 and alive >= 2 and rnd() < difficulty:
        if attacking >= max_attacking:
            return None, None, "enough groups attacking"
        return "hunt", "", "lost contact"
    return None, None, "nothing to do"


def _near(s, g):
    return int(g.get("dist") or 9999) < 200


class Commander(threading.Thread):
    def __init__(self, ctx, cfg, log=None):
        super().__init__(daemon=True, name="commander")
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        c = cfg.get("commander") or {}
        self.every = float(c.get("every_s", 10))
        self.difficulty = float(c.get("difficulty", (cfg.get("tactics") or {}).get("difficulty", 0.6)))
        self.max_attacking = int(c.get("max_attacking", 2))
        self.recovery_s = float(c.get("recovery_s", 60))
        self.range_m = float(c.get("range_m", 1500))
        self._stop = threading.Event()
        self.last: dict = {}
        self.history: list = []

    def stop(self):
        self._stop.set()

    def recovering(self, sits) -> bool:
        j = self.ctx.get("journal")
        if j is None:
            return False
        hits = [r for r in j.recent(self.recovery_s, 20) if r.get("kind") == "player_hit"]
        return any(s.get("health") == "badly wounded" for s in sits.values()) or len(hits) >= 3

    def step(self):
        b = self.ctx.get("bridge")
        if b is None:
            return []
        r = b.query(f"[{int(self.range_m)}] call AIZ12_fnc_groupsBrief", timeout=8)
        if not isinstance(r, dict) or not r.get("ok"):
            return []
        groups = r.get("groups") or []
        eyes = self.ctx.get("eyes")
        sits = eyes.get() if eyes is not None else {}
        attacking = sum(1 for g in groups if g.get("play") in ATTACK_PLAYS)
        rec = self.recovering(sits)
        done = []
        now = time.time()
        for g in groups:
            k = g.get("group")
            if now - self.last.get(k, 0) < 25:
                continue
            if k in (self.ctx.get("passive") or ()):            # V014: a passive / parley group is left alone
                continue
            play, target, why = choose(g, sits, difficulty=self.difficulty, attacking=attacking,
                                       max_attacking=self.max_attacking, recovering=rec)
            if not play:
                continue
            res = b.query(f'["{k}", "{play}", "{target or ""}", 60] call AIZ12_fnc_play', timeout=6)
            self.last[k] = now
            if isinstance(res, dict) and res.get("ok"):
                if play in ATTACK_PLAYS:
                    attacking += 1
                line = f"commander: {k} -> {play} ({why})"
                self.log("game", line)
                self.history = (self.history + [f"{time.strftime('%H:%M')} {line}"])[-30:]
                done.append((k, play))
        return done

    def run(self):
        while not self._stop.is_set():
            st = self.ctx.get("state")
            try:
                if st is None or st.ready():
                    self.step()
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"commander: {e}")
            self._stop.wait(self.every)
