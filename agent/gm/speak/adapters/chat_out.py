"""The chat output adapter: delivery is the `speak` action itself (gm.speak.outbox); its END done is the receipt."""
from __future__ import annotations

from gm.speak.adapters.base import OutputAdapter


class ChatOut(OutputAdapter):
    name = "chat"

    def __init__(self, outbox):
        self.outbox = outbox

    def deliver(self, voice: str, text: str, receipt) -> None:
        r = self.outbox.say(voice, text, purpose=f"adapter:{voice}:{text[:40]}")
        receipt("queued" if not isinstance(r, dict) else "refused")
