"""Listen adapter protocol (D6 §7): an input adapter produces speech events {who, text, channel, t, confidence}.
V021.0 has chat (chat_in) and a null speech-to-text slot; a radio-mod listener is a later adapter."""
from __future__ import annotations


class ListenAdapter:
    name = "base"

    def poll(self) -> list:
        raise NotImplementedError
