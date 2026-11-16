"""One append-only journal file per session (moved from V020P curator/journal.py).

Each entry is one JSON line, written and flushed to disk before the call returns, so a record exists before anything
that depends on it happens.

WP0 keeps V020P's line format (`seq`, `t`, `kind` and the record's fields side by side) so that the moved report,
the replay tests and V020P's own journals all read the same way. The envelope of V021 D3 §6.1 (`t_wall`,
`t_mission`, `epoch`, `cause`, `data`) is adopted in a later package; see journal/BUILD_NOTES.md.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from gm.core.ids import new_controller_id  # noqa: F401  (re-exported: V020P imported it from here)
from gm.core.redact import redact, scrub  # noqa: F401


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
