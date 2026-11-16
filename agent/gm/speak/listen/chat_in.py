"""Chat as a listen adapter: the existing chat intake (gm.sense.chat) already produces these events; this adapter
exposes them in the speech-event shape for anything that wants one interface for typed and spoken input."""
from __future__ import annotations

from gm.speak.listen.base import ListenAdapter


class ChatIn(ListenAdapter):
    name = "chat"

    def __init__(self):
        self.queue: list = []

    def push(self, obs: dict):
        self.queue.append({"who": obs.get("who"), "text": obs.get("text"), "channel": obs.get("channel"),
                           "t": obs.get("t"), "confidence": 1.0, "source": "chat"})

    def poll(self) -> list:
        out, self.queue = self.queue, []
        return out
