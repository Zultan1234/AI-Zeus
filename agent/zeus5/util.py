"""Console output, JSONL stage trace, ids, secret redaction."""
from __future__ import annotations

import json
import os
import random
import string
import sys
import threading
import time
from pathlib import Path

_print_lock = threading.Lock()
_SECRETS: set[str] = set()
QUIET = False

COLORS = {"observe": "\033[90m", "plan": "\033[96m", "spec": "\033[94m", "retrieve": "\033[94m",
          "match": "\033[95m", "code": "\033[93m", "validate": "\033[93m", "execute": "\033[33m",
          "verify": "\033[92m", "outcome": "\033[92m", "memory": "\033[37m", "wait": "\033[90m",
          "system": "\033[90m", "warn": "\033[91m", "game": "\033[95m", "operator": "\033[97m", "RESET": "\033[0m"}

if os.name == "nt":  # enable ANSI colours on Windows 10+ consoles
    try:
        os.system("")
    except Exception:
        pass


def register_secret(s: str | None):
    if s and len(s) > 6:
        _SECRETS.add(s)


def redact(text: str) -> str:
    for s in _SECRETS:
        text = text.replace(s, "***REDACTED***")
    return text


def log(role: str, msg: str):
    if QUIET:
        return
    ts = time.strftime("%H:%M:%S")
    col, rst = COLORS.get(role, ""), COLORS["RESET"]
    with _print_lock:
        try:
            print(f"{col}{ts} [{role.upper():<8}]{rst} {redact(str(msg))}", flush=True)
        except UnicodeEncodeError:
            print(f"{ts} [{role.upper():<8}] {redact(str(msg)).encode('ascii', 'replace').decode()}", flush=True)


class Trace:
    """Structured, redacted JSONL log of every stage's inputs and outputs."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def stage(self, stage: str, **data):
        rec = {"ts": time.time(), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "stage": stage, **data}
        line = redact(json.dumps(rec, default=str))
        with self._lock:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        return rec


def new_action_id() -> str:
    return "A" + time.strftime("%m%d%H%M%S") + "".join(random.choices(string.ascii_uppercase + string.digits, k=4))


def short(obj, n=220) -> str:
    s = obj if isinstance(obj, str) else json.dumps(obj, default=str)
    return s if len(s) <= n else s[: n - 3] + "..."


def eprint(*a):
    print(*a, file=sys.stderr)
