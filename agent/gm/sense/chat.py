"""Chat intake (moved from V020P curator/sensing.py, unchanged).

Chat keeps its channel and goes through V020's callout filter (RD14): Arma's automatic radio callouts never become
player speech. System lines (no sender) and the server copy without a channel are dropped.
"""
from __future__ import annotations

from gm.link.lines import CALLOUT_RE, CHANNELS


def is_callout(text: str) -> bool:
    return bool(CALLOUT_RE.match(text or ""))


def chat_observation(m) -> dict:
    """A CHAT_RE match -> a `chat` or `chat_ignored` observation."""
    who, what, ch = m.group(1), m.group(2), m.group(3)
    if ch is None:
        return {"type": "chat_ignored", "who": who, "text": what[:120], "reason": "server copy without channel"}
    channel = CHANNELS.get(ch, "unknown")
    if not who.strip():
        return {"type": "chat_ignored", "who": who, "text": what[:120], "reason": "system message (no sender)",
                "channel": channel}
    if is_callout(what):
        return {"type": "chat_ignored", "who": who, "text": what[:120], "reason": "engine callout", "channel": channel}
    return {"type": "chat", "who": who, "text": what, "channel": channel, "channel_id": ch,
            "is_player": m.group(5) == "1", "in_vehicle": m.group(6) == "1", "sentence_type": m.group(4)}
