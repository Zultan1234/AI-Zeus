"""V010 tactics officer: enemy groups use good small-unit tactics, chosen by CODE from the situation ($0, no model).

Every `every_s` it reads AIZ10_fnc_groupsBrief (every hostile group near the players + what the players do) and
picks a behaviour per group: rush, hunt, creep, cqb, assault (a flank), retreat, camp. With LAMBS loaded the mission
runs the LAMBS group tasks; without LAMBS it uses vanilla waypoints.

"PvP-level" comes from good tactics, not cheating: normal vision and reactions, and the fairness rules from the
friend's v9.1 build stay on:
  - at most 2 attack directions at once (3 on difficulty >= 0.85)
  - never close the players' last escape gap (below 110 degrees)
  - 60 s without new attacks after a player goes down; no attacks on a badly hurt squad
  - big moves are announced first by HQ ("movement to your north-east")
  - a group keeps its behaviour at least `min_task_s`; Director / operator orders are never overridden (hold)
`difficulty` (0..1) sets how often the clever behaviour is used instead of the plain one. The choice is
deterministic for a group in a given 2-minute window, so the officer never flip-flops.
"""
from __future__ import annotations

import hashlib
import math
import threading
import time

COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]
OFFENSIVE = {"rush", "hunt", "creep", "assault", "cqb"}


def bearing(a, b) -> float:
    return (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) + 360) % 360


def compass(deg: float) -> str:
    return COMPASS[int(((deg % 360) + 22.5) // 45) % 8]


def ang_diff(a, b) -> float:
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def largest_gap(bearings: list[float]) -> float:
    """Largest empty angle around the players (360 when nobody is around)."""
    if not bearings:
        return 360.0
    bs = sorted(b % 360 for b in bearings)
    gaps = [bs[i + 1] - bs[i] for i in range(len(bs) - 1)] + [360 - bs[-1] + bs[0]]
    return max(gaps)


def axes(bearings: list[float], width=60.0) -> int:
    """How many separate attack directions (bearings closer than `width` count as one)."""
    n, used = 0, []
    for b in sorted(bearings):
        if not any(ang_diff(b, u) < width for u in used):
            used.append(b)
            n += 1
    return n


def offset(pos, brg, dist):
    r = math.radians(brg)
    return [round(pos[0] + math.sin(r) * dist), round(pos[1] + math.cos(r) * dist)]


class TacticsOfficer(threading.Thread):
    def __init__(self, ctx, cfg, log=print):
        super().__init__(daemon=True, name="tactics")
        self.ctx, self.cfg, self.log = ctx, cfg, log
        t = dict({"difficulty": 0.6, "every_s": 12, "min_task_s": 120, "range_m": 1500, "warn_gap_s": 120,
                  "recovery_s": 60, "max_squad_damage": 0.55}, **(cfg.get("tactics") or {}))
        self.t = t
        self._stop = threading.Event()
        self.last_down = -1e9
        self.last_warn = -1e9
        self.decisions: list = []

    def stop(self):
        self._stop.set()

    # ------------------------------------------------------------ pure decision logic (tested)
    def clever(self, key: str, now: float) -> bool:
        """Deterministic per group and 2-minute window: same situation, same choice - never flip-flops."""
        h = int(hashlib.sha1(f"{key}|{int(now // 120)}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        return h < float(self.t["difficulty"])

    def decide(self, brief: dict, now: float | None = None) -> list[dict]:
        """-> [{key, task, pos, radius, why}] for the groups whose behaviour should change."""
        now = time.time() if now is None else now
        players = brief.get("players") or []
        groups = brief.get("groups") or []
        if not players or not groups:
            return []
        cx = sum(p["pos"][0] for p in players) / len(players)
        cy = sum(p["pos"][1] for p in players) / len(players)
        center = [cx, cy]
        if any(p.get("down") for p in players):
            self.last_down = now
        squad_dmg = sum(p.get("damage", 0) for p in players) / len(players)
        recovering = now - self.last_down < float(self.t["recovery_s"]) or squad_dmg > float(self.t["max_squad_damage"])
        indoors = [p for p in players if p.get("indoors") and p.get("building")]
        max_axes = int(self.t.get("max_axes") or (3 if float(self.t["difficulty"]) >= 0.85 else 2))

        # who is already pressing, from where
        attacking = {g["key"]: bearing(center, g["pos"]) for g in groups if g.get("task") in OFFENSIVE and g.get("alive", 0) > 0}
        near = [bearing(center, g["pos"]) for g in groups if g.get("dist", 9e9) < 1000 and g.get("alive", 0) > 0]
        out = []
        for g in sorted(groups, key=lambda g: g.get("dist", 9e9)):
            key = g["key"]
            if g.get("hold") or g.get("static") or g.get("alive", 0) <= 0 or g.get("dist", 9e9) > float(self.t["range_m"]):
                continue
            if g.get("task") and g.get("taskAge", 9e9) < float(self.t["min_task_s"]):
                continue
            b = bearing(center, g["pos"])
            strength = g.get("alive", 0) / max(1, g.get("size", g.get("alive", 1)))
            task, pos, radius, why = None, list(g["pos"]), 300, ""
            # 1. a broken group pulls back, away from the players
            if strength < 0.4 and g.get("contact"):
                task, pos, why = "retreat", offset(center, b, g["dist"] + 400), f"broken ({g['alive']}/{g['size']})"
            elif recovering:
                if g.get("task") in OFFENSIVE:
                    task, why = "camp", "players recovering - pressure off"
            # 2. players inside a building close by: clear it room by room
            elif indoors and g.get("contact") and not g.get("vehicle") and g["dist"] < 400 and self.clever(key, now):
                tgt = min(indoors, key=lambda p: (p["pos"][0] - g["pos"][0]) ** 2 + (p["pos"][1] - g["pos"][1]) ** 2)
                task, pos, radius, why = "cqb", tgt["building"], 40, "players in a building"
            # 3. in contact and strong enough: flank instead of standing in the open
            elif g.get("contact") and g.get("alive", 0) >= 4 and not g.get("vehicle") and g["dist"] < 600 and self.clever(key, now):
                side = 1 if int(hashlib.sha1(key.encode()).hexdigest(), 16) % 2 else -1
                fb = (b + side * 70) % 360
                task, pos, radius, why = "assault", offset(center, fb, 120), 150, f"flank from the {compass(fb)}"
            # 4. close, aware, not in contact: creep up
            elif not g.get("contact") and g["dist"] < 350 and not g.get("vehicle") and self.clever(key, now):
                task, radius, why = "creep", 400, "close but unseen"
            # 5. players hiding / holding still within reach: hunt them
            elif not g.get("contact") and g["dist"] < 900 and all(p.get("speed", 0) < 4 for p in players) and self.clever(key, now):
                task, radius, why = "hunt", 1000, "players holding still"
            # 6. vehicles in contact push in fast
            elif g.get("vehicle") in ("car", "truck") and g.get("contact") and g["dist"] < 800:
                task, radius, why = "rush", 900, "motorised push"
            if task is None or task == g.get("task"):
                continue
            if task in OFFENSIVE:
                # fairness: max attack directions, never close the last escape gap
                pressing = list(attacking.values()) + [b]
                if axes(pressing) > max_axes:
                    continue
                others = [x for x in near if ang_diff(x, b) > 1] + [b]
                if largest_gap(others) < 110:
                    continue
                attacking[key] = b
            out.append({"key": key, "task": task, "pos": pos, "radius": radius, "why": why, "bearing": b,
                        "vehicle": g.get("vehicle", "")})
        return out

    def warning(self, decisions: list, now: float) -> str | None:
        """Big moves are telegraphed: 2+ new attacks, or a motorised push."""
        big = [d for d in decisions if d["task"] in ("assault", "rush", "hunt")]
        if not big or (len(big) < 2 and not any(d["vehicle"] for d in big)):
            return None
        if now - self.last_warn < float(self.t["warn_gap_s"]):
            return None
        self.last_warn = now
        dirs = sorted({compass(d["bearing"]) for d in big})
        what = "vehicles moving" if any(d["vehicle"] for d in big) else "movement"
        return f"heads up, {what} to your {' and '.join(dirs[:2])}. Looks like they're coming for you."

    # ------------------------------------------------------------ loop
    def tick(self):
        bridge = self.ctx["bridge"]
        brief = bridge.query(f"[{int(self.t['range_m']) + 500}] call AIZ10_fnc_groupsBrief", timeout=6)
        if not isinstance(brief, dict) or not brief.get("ok"):
            return []
        now = time.time()
        ds = self.decide(brief, now)
        for d in ds:
            r = bridge.query(f'["{d["key"]}", "{d["task"]}", [{d["pos"][0]}, {d["pos"][1]}], {d["radius"]}] call AIZ10_fnc_groupTask', timeout=6)
            ok = isinstance(r, dict) and r.get("ok")
            self.log("director" if ok else "warn", f"tactics: {d['key']} -> {d['task']} ({d['why']})" + ("" if ok else f" FAILED {r}"))
            mem = self.ctx.get("memory")
            if ok and mem is not None:
                mem.beat("tactics", f"{d['key']} {d['task']}: {d['why']}")
        line = self.warning(ds, now)
        chat = self.ctx.get("chat")
        if line and chat is not None and hasattr(chat, "push_voice"):
            cs = (self.cfg.get("hq_persona") or {}).get("callsign", "HQ")
            chat.push_voice("line", {"text": f"All units, {cs}, {line}", "identity": "HQ"})
        self.decisions = (self.decisions + ds)[-50:]
        return ds

    def run(self):
        while not self._stop.wait(float(self.t["every_s"])):
            try:
                st = self.ctx["state"]
                if not self.cfg.get("features", {}).get("tactics", True) or not st.ready():
                    continue
                self.tick()
            except Exception as e:  # noqa: BLE001 - never kill the agent
                self.log("warn", f"tactics: {type(e).__name__}: {e}")
