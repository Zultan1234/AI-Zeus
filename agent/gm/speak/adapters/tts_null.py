"""NullTTS (D6 §7): a text-to-speech adapter that speaks nothing and returns receipts, for tests and as the slot a
TeamSpeak / Task Force Radio voice will fill later."""
from __future__ import annotations

from gm.speak.adapters.base import OutputAdapter


class NullTTS(OutputAdapter):
    name = "tts_null"

    def __init__(self, interrupt_next: bool = False):
        self.log: list = []
        self.interrupt_next = interrupt_next

    def deliver(self, voice: str, text: str, receipt) -> None:
        self.log.append((voice, text))
        if self.interrupt_next:
            self.interrupt_next = False
            receipt("interrupted")
        else:
            receipt("completed")
