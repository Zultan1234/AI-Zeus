"""Live check: every few seconds the code asks the game about everything in the registry and writes the
real state back (alive count, dead, destroyed, gone, position). Models never set states."""
from __future__ import annotations

import threading
import time


def apply_status(registry, status: dict) -> list:
    """status = AIZ6_fnc_status reply. Returns the list of (key, new_state) transitions."""
    changes = []
    for key, it in ((status or {}).get("items") or {}).items():
        e = registry.entity(key)
        if not e:
            continue
        if e["kind"] in ("objective", "site", "marker") and not it.get("exists"):
            continue                                   # V014: an objective is an area, not an object (V013: "gravia_cp -> gone")
        if not it.get("exists"):
            new, alive, pos = ("dead" if e["kind"] in ("character", "civilians", "squad") else "gone"), 0, None
        elif it.get("kind") == "group":
            alive = int(it.get("alive") or 0)
            new, pos = ("dead" if alive == 0 else ("alive" if e["state"] in ("alive", "unknown") else e["state"])), it.get("pos")
        else:
            alive = None
            ok = bool(it.get("alive"))
            if e["kind"] in ("character",) or it.get("kind") == "man":
                new = "alive" if ok else "dead"
            else:
                new = "alive" if ok else "destroyed"
            if ok and e["state"] not in ("alive", "unknown"):
                new = e["state"]                       # captured / fled stay as the code set them
            pos = it.get("pos")
        before = e["state"]
        registry.set_state(key, new, alive, pos)
        if new != before:
            changes.append((key, new))
    return changes


class LiveSync(threading.Thread):
    def __init__(self, registry, query, every_s=10.0, log=None):
        super().__init__(daemon=True, name="livesync")
        self.registry, self.query, self.every, self.log = registry, query, every_s, log or (lambda *a: None)
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def tick(self):
        keys = self.registry.live_keys(60)
        if not keys:
            return []
        expr = "[[" + ", ".join('"' + k.replace('"', "") + '"' for k in keys) + "]] call AIZ6_fnc_status"
        st = self.query(expr)
        if not isinstance(st, dict) or not st.get("ok"):
            return []
        return apply_status(self.registry, st)

    def run(self):
        while not self._stop.is_set():
            time.sleep(self.every)
            try:
                for key, new in self.tick():
                    self.log("game", f"registry: {key} -> {new}")
            except Exception as e:
                self.log("warn", f"livesync: {type(e).__name__}: {e}")
