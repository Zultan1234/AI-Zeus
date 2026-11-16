"""Ids (moved from V020P curator/journal.py, unchanged)."""
from __future__ import annotations

import secrets
import time


def new_controller_id() -> str:
    """Unique across Python restarts: a random nonce plus the start time."""
    return f"C{time.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"


class ActionIds:
    """Action and query ids (D4 §2.2): `a-<nonce>-<n>` / `q-<nonce>-<n>`, with a 6-character nonce made at process
    start. Every nonce ever used is kept in `<journal>/action_nonces.json`, so a restarted agent never reuses one and
    no id collides with an earlier session's. The gate controller id is `v021-<nonce>`."""

    def __init__(self, journal_dir=None, nonce: str | None = None):
        import json
        from pathlib import Path
        self.path = Path(journal_dir) / "action_nonces.json" if journal_dir else None
        used = []
        if self.path is not None and self.path.exists():
            try:
                used = list(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                used = []
        n = nonce
        while n is None or n in used:
            n = secrets.token_hex(3)
        self.nonce = n
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps((used + [n])[-500:]), encoding="utf-8")
        self._a = 0
        self._q = 0

    @property
    def controller(self) -> str:
        return f"v021-{self.nonce}"

    def action(self) -> str:
        self._a += 1
        return f"a-{self.nonce}-{self._a}"

    def query(self) -> str:
        self._q += 1
        return f"q-{self.nonce}-{self._q}"
