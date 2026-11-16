"""The silence gate (D6 §5): applied to every granted line before it is rendered and sent.

Drop when: the audience is in contact and it is not a reply to a direct question; the same voice said the same
thing in the last `speak.same_line_s` (10 min); the audience is in stand-down and it is not a reply; the
unsolicited budget (`speak.unsolicited_per_10min`) is spent. A dropped line is journaled with its reason."""
from __future__ import annotations


class Silence:
    def __init__(self, cfg: dict):
        s = cfg.get("speak") or (cfg.get("sections") or {}).get("speak") or {}
        self.same_s = float(s.get("same_line_s", 600))
        self.budget = int(s.get("unsolicited_per_10min", 3))
        self.said: list = []              # (t, voice, text, unsolicited)

    def why_drop(self, voice: str, text: str, reply: bool, asmt: dict | None, now: float) -> str:
        b = (asmt or {}).get("belief") or {}
        if b.get("contact", 0) > 0 and not reply:
            return "the players are in contact and nobody asked"
        if (asmt or {}).get("standdown") and not reply:
            return "stand-down: only replies"
        norm = " ".join(text.lower().split())
        if any(v == voice and " ".join(t2.lower().split()) == norm and now - t < self.same_s for t, v, t2, _ in self.said):
            return "the same voice said the same thing in the last 10 minutes"
        if not reply and sum(1 for t, _, _, u in self.said if u and now - t < 600) >= self.budget:
            return "the unsolicited speech budget is spent"
        return ""

    def note(self, voice: str, text: str, reply: bool, now: float):
        self.said = (self.said + [(now, voice, text, not reply)])[-100:]
