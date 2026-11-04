"""V013 TOWN LIFE (agent side). The mission builds the people (aizeus13_life.sqf); this decides WHICH towns live and HOW.

* By default the world is lived in: towns within `auto_radius_m` of a player are registered at `default_level` (calm).
  The mission only builds a town while a player is near (< 1.1 km) and removes it when everyone is far, so this is cheap.
* An operation decides its towns: the designer writes "towns": [{"town", "level": none|low|normal|busy,
  "mood": calm|tense|fearful, "police", "market", "cars": locked|mixed|open}] (an insurgent-held village = low + fearful,
  no police, no market; a peaceful village where a contact lives = normal + calm; a town the enemy evacuated = none).
  Without it, code uses the op type (OP_DEFAULTS).
* The Director / officers can change a town with the town_life tool.
Dead civilians are remembered by the mission (the town comes back emptier and fearful); the Director hears about it.
"""
from __future__ import annotations

import math
import re
import threading
import time

LEVELS = ["none", "low", "normal", "busy"]
MOODS = ["calm", "tense", "fearful"]
RADIUS = {"namecitycapital": 420, "namecity": 320, "namevillage": 210}
# op type -> how the objective town lives (the rest of the map stays at the default)
OP_DEFAULTS = {
    "raid": ("low", "tense"), "hostage_rescue": ("low", "fearful"), "hvt_capture": ("normal", "tense"), "recon": ("normal", "calm"),
    "convoy_ambush": ("low", "tense"), "sabotage": ("low", "tense"), "defend": ("none", "fearful"), "patrol": ("normal", "calm"),
    "search_and_destroy": ("low", "fearful"), "meet_contact": ("normal", "calm"), "intel": ("normal", "tense"),
    "rescue": ("low", "fearful"), "clear": ("low", "fearful"),
}


def town_id(name: str) -> str:
    return "T_" + re.sub(r"[^A-Za-z0-9]", "", str(name))[:24]


class TownLife(threading.Thread):
    def __init__(self, ctx, cfg, log=None):
        super().__init__(daemon=True, name="town-life")
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        c = cfg.get("life") or {}
        self.on = bool(c.get("enabled", True))
        self.default_level = str(c.get("default_level", "low"))
        self.auto_radius = float(c.get("auto_radius_m", 2500))
        self.every = float(c.get("every_s", 45))
        self.towns: dict = {}                  # name -> {id, pos, r, level, mood, opts, by}
        self.status_cache: dict = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    @property
    def bridge(self):
        return self.ctx.get("bridge") or getattr(self.ctx.get("tools"), "bridge", None)

    def _places(self):
        st = self.ctx.get("state")
        if st is None:
            return []
        try:
            st.ensure_places()
        except Exception:  # noqa: BLE001
            return []
        return [p for p in (getattr(st, "places", None) or []) if str(p[1]).lower() in RADIUS]

    def place(self, name: str):
        n = str(name).strip().lower()
        for p in self._places():
            if str(p[0]).lower() == n:
                return p
        for p in self._places():
            if n and n in str(p[0]).lower():
                return p
        return None

    # ------------------------------------------------------------------ set one town
    def set(self, town: str, level: str = "normal", mood: str = "calm", police=None, market=None, cars: str | None = None,
            animals=None, by: str = "code", pos=None) -> str:
        level = str(level or "normal").lower()
        mood = str(mood or "calm").lower()
        if level not in LEVELS:
            return f"INVALID: level must be one of {', '.join(LEVELS)}"
        if mood not in MOODS:
            mood = "calm"
        p = self.place(town)
        if p is None and pos is None:
            return f"NOT_FOUND: no town or village called {town!r} (towns: use a map name like Kavala, Gravia)"
        name = p[0] if p else str(town)
        center = list(pos[:2]) if pos is not None else list(p[2][:2])
        r = RADIUS.get(str(p[1]).lower(), 220) if p else 220
        opts = {"police": police if police is not None else (level in ("normal", "busy") and mood != "fearful"),
                "market": market if market is not None else (mood == "calm"),
                "cars": True, "car_access": cars or ("locked" if mood == "fearful" else "mixed"),
                "animals": animals if animals is not None else True}
        b = self.bridge
        if b is None:
            return "FAILED: no bridge"
        tid = town_id(name)
        arr = "[" + ", ".join(f'["{k}", {str(v).lower() if isinstance(v, bool) else chr(34) + str(v) + chr(34)}]' for k, v in opts.items()) + "]"
        res = b.query(f'["{tid}", [{round(center[0])}, {round(center[1])}], {r}, "{level}", {arr}, "{mood}"] call AIZ13_fnc_life', timeout=8)
        if not (isinstance(res, dict) and res.get("ok")):
            return f"FAILED: town life {name}: {res}"
        with self._lock:
            self.towns[name] = {"id": tid, "pos": center, "r": r, "level": level, "mood": mood, "opts": opts, "by": by, "t": time.time()}
        self.log("game", f"town life: {name} -> {level}, {mood}" + (f" (police {'yes' if opts['police'] else 'no'}, market "
                                                                   f"{'yes' if opts['market'] else 'no'}, cars {opts['car_access']})" if level != "none" else "")
                 + f" [{by}]")
        return (f"{name}: {level}" + (f", {mood}; police {'yes' if opts['police'] else 'no'}, market {'yes' if opts['market'] else 'no'}, "
                                      f"parked cars {opts['car_access']}" if level != "none" else " (nobody in the streets)")
                + ". Built only while players are near it.")

    # ------------------------------------------------------------------ an operation decides its towns
    def for_operation(self, plan: dict, area: str = "", area_pos=None):
        towns = plan.get("towns") if isinstance(plan, dict) else None
        done = []
        if isinstance(towns, list) and towns:
            for t in towns[:4]:
                if isinstance(t, dict) and t.get("town"):
                    out = self.set(t["town"], t.get("level", "normal"), t.get("mood", "calm"), t.get("police"), t.get("market"),
                                   t.get("cars"), by="operation")
                    done.append(out)
            return done
        lvl, mood = OP_DEFAULTS.get(str((plan or {}).get("type", "")).lower(), ("low", "tense"))
        p = self.place(area) if area else None
        if p is None and area_pos is not None:
            near = sorted(self._places(), key=lambda q: math.dist(q[2][:2], area_pos[:2]))
            p = near[0] if near and math.dist(near[0][2][:2], area_pos[:2]) < 600 else None
        if p is not None:
            done.append(self.set(p[0], lvl, mood, by="operation"))
        return done

    # ------------------------------------------------------------------ views
    def status(self, max_age=20) -> list:
        now = time.time()
        if now - self.status_cache.get("t", 0) < max_age:
            return self.status_cache.get("rows", [])
        b = self.bridge
        rows = b.query("call AIZ13_fnc_lifeStatus", timeout=6) if b is not None else None
        rows = rows if isinstance(rows, list) else []
        self.status_cache = {"t": now, "rows": rows}
        return rows

    def nearest_with_cars(self, pos, max_m=1500):
        best = None
        with self._lock:
            towns = dict(self.towns)
        for name, t in towns.items():
            if t["level"] == "none" or t["opts"].get("car_access") == "locked":
                continue
            d = math.dist(pos[:2], t["pos"][:2])
            if d <= max_m and (best is None or d < best[0]):
                best = (d, name)
        return best[1] if best else None

    def brief(self) -> str:
        """For the Director: which towns live and how (one line each), and civilians killed."""
        rows = self.status()
        by_id = {t["id"]: n for n, t in self.towns.items()}
        out = []
        for tid, level, mood, state, people, cars, dead, dist in rows:
            if level == "none" and not dead:
                continue
            out.append(f"{by_id.get(tid, tid)}: {level}/{mood}, {state}" + (f", {people} people, {cars} parked cars" if state == "active" else "")
                       + (f", {dead} CIVILIANS KILLED" if dead else ""))
        return "; ".join(out[:5])

    # ------------------------------------------------------------------ default life near the players
    def tick(self):
        st = self.ctx.get("state")
        if st is None or not self.on or self.default_level == "none":
            return
        pls = [p["pos"] for p in st.players() if p.get("pos")]
        if not pls:
            return
        for p in self._places():
            if p[0] in self.towns:
                continue
            if min(math.dist(p[2][:2], q[:2]) for q in pls) <= self.auto_radius:
                self.set(p[0], self.default_level, "calm", by="default")

    def run(self):
        while not self._stop.is_set():
            st = self.ctx.get("state")
            try:
                if st is None or st.ready():
                    self.tick()
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"town life: {e}")
            self._stop.wait(self.every)
