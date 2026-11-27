"""Talking to the AI Zeus agent (V027_SPUI) on this PC: its dashboard server is also the voice link."""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class Agent:
    def __init__(self, url: str = "http://127.0.0.1:8765", timeout: float = 30):
        self.url, self.timeout = url.rstrip("/"), timeout
        self.ok = False

    def _req(self, path, data=None, timeout=None):
        req = urllib.request.Request(self.url + path, data=json.dumps(data).encode() if data is not None else None,
                                     method="POST" if data is not None else "GET", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                self.ok = True
                return json.loads(r.read() or b"null")
        except (urllib.error.URLError, OSError, ValueError):
            self.ok = False
            return None

    def next(self, after: int, wait: float = 20) -> list:
        return self._req(f"/api/voice/next?after={after}&wait={wait}", timeout=wait + 10) or []

    def heard(self, player: str, text: str, secs: float) -> dict:
        return self._req("/api/voice/heard", {"player": player, "text": text, "secs": secs}, timeout=10) or {}

    def status(self, d: dict):
        return self._req("/api/voice/status", d, timeout=5)
