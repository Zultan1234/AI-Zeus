"""Redaction (moved from V020P curator/journal.py, unchanged).

Anything that looks like an API key is never written (the owner's rule: keys only in the start .bat). Text values
under secret-like names are blanked; numbers are kept (token counts are not secrets) [ARMA lesson, 2026-11-15].
"""
from __future__ import annotations

import re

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
