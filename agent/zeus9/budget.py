"""V009 resource rules: what an order may cost, the wishlist of things the AI couldn't do, and the
'nothing changed' check that lets the Director skip a follow-up cycle (signal-to-token)."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path


class OrderCost:
    """USD spent per order (all agent calls made while that order was the current one)."""

    def __init__(self, soft_usd=0.02, hard_usd=0.045):
        self.soft, self.hard = float(soft_usd), float(hard_usd)
        self._c: dict = {}
        self._skill_fails: dict = {}
        self._lock = threading.Lock()

    def add(self, oid, usd):
        if not oid:
            return
        with self._lock:
            self._c[oid] = self._c.get(oid, 0.0) + float(usd or 0)

    def cost(self, oid) -> float:
        with self._lock:
            return self._c.get(oid, 0.0)

    def level(self, oid) -> str:
        c = self.cost(oid)
        return "hard" if c >= self.hard else ("soft" if c >= self.soft else "ok")

    def skill_failed(self, oid):
        with self._lock:
            self._skill_fails[oid] = self._skill_fails.get(oid, 0) + 1

    def skill_fails(self, oid) -> int:
        with self._lock:
            return self._skill_fails.get(oid, 0)


class Wishlist:
    """Things players asked for that the AI could not do (for the next version). Deduplicated by text."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            self.items = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.items = []

    def add(self, request: str, reason: str, who: str = ""):
        key = " ".join(str(request).lower().split())[:120]
        with self._lock:
            for it in self.items:
                if it.get("key") == key:
                    it["count"] = it.get("count", 1) + 1
                    it["last_reason"] = reason[:300]
                    break
            else:
                self.items.append({"key": key, "request": str(request)[:300], "reason": reason[:300], "who": who,
                                   "first": time.strftime("%Y-%m-%d %H:%M"), "count": 1})
            try:
                self.path.write_text(json.dumps(self.items, indent=1))
            except OSError:
                pass

    def text(self, n=12) -> str:
        with self._lock:
            return "\n".join(f"- {it['request']} (x{it.get('count', 1)}): {it.get('last_reason') or it['reason']}" for it in self.items[-n:]) or "(empty)"


def fingerprint(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()
