"""One append-only journal file per session (handoff 4: "State and journal"). Each entry is one JSON line, written
and flushed to disk before the call returns, so a record exists before anything that depends on it happens."""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

# anything that looks like an API key is never written (handoff 2.12; the user's rule: keys only in the start .bat)
_SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|(?i:api[_-]?key)\s*[=:]\s*[^\s\"',}\]]+)")


_SECRET_KEY = re.compile(r"(?i)(api[_-]?key|secret|token|password)")


def redact(text: str) -> str:
    return _SECRET_RE.sub("***", text)


def scrub(obj):
    """Redacts every string inside a record BEFORE it is turned into JSON, so the line always stays valid JSON."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: ("***" if isinstance(k, str) and _SECRET_KEY.search(k) and isinstance(v, str) else scrub(v))
                for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub(v) for v in obj]
    return obj


def new_controller_id() -> str:
    """Unique across Python restarts: a random nonce plus the start time (handoff 6.1 uses it as the id prefix)."""
    return f"C{time.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"


class Journal:
    def __init__(self, folder: Path, controller_id: str, prefix: str = "session"):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.controller_id = controller_id
        self.path = self.folder / f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{controller_id.split('-')[-1]}.jsonl"
        self._lock = threading.Lock()
        self._seq = 0
        self._fh = open(self.path, "a", encoding="utf-8")

    def write(self, kind: str, **data) -> dict:
        with self._lock:
            self._seq += 1
            rec = {"seq": self._seq, "t": round(time.time(), 3), "kind": kind, **data}
            line = json.dumps(scrub(json.loads(json.dumps(rec, default=str))), ensure_ascii=False)
            self._fh.write(line + "\n")
            self._fh.flush()
            try:
                os.fsync(self._fh.fileno())
            except OSError:
                pass
            return rec

    def close(self):
        with self._lock:
            try:
                self._fh.close()
            except OSError:
                pass


def read(path: Path) -> list:
    out = []
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if ln:
            out.append(json.loads(ln))
    return out
