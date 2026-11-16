"""Output adapter protocol (D6 §7). An adapter turns a delivered line into sound or text somewhere. V021.0 delivers
text through the gate's `speak` verb (chat_out); text-to-speech over a radio mod is a later adapter with the same
receipts: `completed` writes knowledge, `interrupted` allows one re-issue."""
from __future__ import annotations


class OutputAdapter:
    name = "base"

    def deliver(self, voice: str, text: str, receipt) -> None:
        raise NotImplementedError
