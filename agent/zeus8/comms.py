"""Comms context: what the people on the net have been talking about - separate from (and much smaller than)
the operation context. Lines are appended until the buffer is full; then a LIGHT model compresses it into a
short summary once, and it fills up again (cheap: one compression per ~3k tokens of chat, not per message).
Also the place where later speech-to-text lines will go, so the AI knows what players say to each other.

Facts (who exists, states) are NOT kept here - they live in the registry and are never compressed."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

COMPRESS_SYS = """You compress the chat log of a live Arma 3 session for the game master's radio operator.
Keep: who is who (player names, callsigns), what each player asked for and whether it was answered, promises
made, running jokes, tone between players, anything a player said he will do. Drop small talk details.
Write at most {words} words. Return JSON {{"summary": "..."}}."""


def est_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class CommsContext:
    def __init__(self, path: Path | None = None, max_tokens=3000, keep_after=6, summary_words=120, compress=None, log=None):
        self._lock = threading.Lock()
        self._path = Path(path) if path else None
        self.max_tokens, self.keep_after, self.summary_words = max_tokens, keep_after, summary_words
        self.compress_fn = compress           # callable(system, payload) -> dict
        self.log = log or (lambda *a: None)
        self.summary = ""
        self.lines: list = []
        self.command_notes: list = []
        self.compressions = 0

    # ---- old CommsMemory API (V006/V007 call sites)
    def add(self, who, text):
        with self._lock:
            self.lines.append(f"[{time.strftime('%H:%M')}] {who}: {str(text)[:240]}")
            self._save()

    def note(self, text):
        with self._lock:
            self.command_notes = (self.command_notes + [f"[{time.strftime('%H:%M')}] {text[:240]}"])[-6:]

    def notes(self) -> str:
        with self._lock:
            return "\n".join(self.command_notes[-4:]) or "(none)"

    def recent(self, n=10) -> str:
        with self._lock:
            body = "\n".join(self.lines[-n:]) or "(none)"
            return (f"EARLIER (summary): {self.summary}\n" if self.summary else "") + body

    def render(self) -> str:
        with self._lock:
            return (f"EARLIER (summary): {self.summary}\n" if self.summary else "") + ("\n".join(self.lines) or "(none)")

    def tokens(self) -> int:
        with self._lock:
            return est_tokens(self.summary + "\n".join(self.lines))

    def maybe_compress(self) -> bool:
        """Compress only when full. Returns True if it compressed."""
        if self.tokens() < self.max_tokens or not self.compress_fn:
            return False
        with self._lock:
            old, keep = self.lines[:-self.keep_after], self.lines[-self.keep_after:]
            summary = self.summary
        try:
            out = self.compress_fn(COMPRESS_SYS.format(words=self.summary_words), {"previous_summary": summary, "chat": old})
            new = str((out or {}).get("summary") or "").strip()
        except Exception as e:
            self.log("warn", f"comms compression failed ({e}) - dropping oldest lines instead")
            new = summary
        with self._lock:
            self.summary = " ".join(new.split()[: self.summary_words * 2])
            self.lines = keep + self.lines[len(old) + len(keep):]
            self.compressions += 1
            self._save()
        return True

    def _save(self):
        if not self._path:
            return
        try:
            self._path.write_text(json.dumps({"summary": self.summary, "lines": self.lines[-40:]}, indent=1))
        except OSError:
            pass
