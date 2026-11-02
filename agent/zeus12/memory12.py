"""V012 memory: every mission starts CLEAN.

V011 loaded the last 20 notes of the previous game as if they were current ("AMIR crashed two Pawnees") - so in the
next game Zeus kept looking for an "Amir" who had joined as "PLAYER 1". Now the old notes become ONE short line,
marked as the past, and the chat agent drops topics that came up empty twice (TopicGuard).
"""
from __future__ import annotations

import json
import re
import threading
import time

from zeus5.runtime import Memory


class Memory12(Memory):
    def __init__(self, path, ttl_min=45):
        super().__init__(path, ttl_min)
        old = list(self._data.get("notes") or [])
        self._data["notes"] = []                        # this game starts with no notes
        self.last_session = ""
        try:
            d = json.loads(self._path.read_text()) if self._path.exists() else {}
            prev = d.get("last_session") or ""
        except Exception:  # noqa: BLE001
            prev = ""
        if old:
            txt = " | ".join(str(n.get("text", ""))[:90] for n in old[-5:])
            self.last_session = f"(saved {time.strftime('%d %b')}) {txt}"[:500]
        else:
            self.last_session = str(prev)[:500]
        self._save()

    def _save(self):
        try:
            self._path.write_text(json.dumps({**self._data, "operation": self.operation,
                                              "last_session": getattr(self, "last_session", "")}, indent=1, default=str))
        except OSError:
            pass

    def summary(self):
        out = super().summary()
        if self.last_session:
            out += ("LAST SESSION (the PAST - names, players and places may be different today; never treat it as "
                    "current): " + self.last_session[:300] + "\n")
        return out


class TopicGuard:
    """Names the players stopped caring about: a lookup that found nothing twice, or a topic answered twice."""

    def __init__(self):
        self._lock = threading.Lock()
        self.misses: dict = {}
        self.answered: dict = {}

    def miss(self, name: str):
        n = str(name).strip().lower()
        if not n:
            return
        with self._lock:
            self.misses[n] = self.misses.get(n, 0) + 1

    def answered_topic(self, name: str):
        n = str(name).strip().lower()
        if n:
            with self._lock:
                self.answered[n] = self.answered.get(n, 0) + 1

    def reopen(self, text: str):
        """The player brings it up again himself -> allowed again."""
        low = str(text).lower()
        with self._lock:
            for k in list(self.misses):
                if re.search(r"\b" + re.escape(k) + r"\b", low):
                    self.misses[k] = min(self.misses[k], 1)

    def dropped(self) -> list:
        with self._lock:
            return sorted(k for k, v in self.misses.items() if v >= 2)

    def rule(self) -> str:
        d = self.dropped()
        if not d:
            return ""
        return ("\nDROPPED TOPICS (looked up twice, nothing there - do NOT bring them up again unless the player does in his NEW "
                "message): " + ", ".join(d))


NEWEST_RULE = ("\nANSWER ONLY THE NEW MESSAGES. Everything under COMMS CONTEXT / RECENT CHAT is history and was already "
               "answered - don't answer it again, don't repeat earlier questions or names back to the players.")
