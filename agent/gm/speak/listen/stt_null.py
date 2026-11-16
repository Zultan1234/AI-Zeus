"""NullSTT: a speech-to-text slot that hears nothing (or replays scripted events in tests)."""
from __future__ import annotations

from gm.speak.listen.base import ListenAdapter


class NullSTT(ListenAdapter):
    name = "stt_null"

    def __init__(self, script=None):
        self.script = list(script or [])

    def poll(self) -> list:
        out, self.script = self.script, []
        return out
