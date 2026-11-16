"""Stand-down (moved from V020P curator/assess.py, unchanged).

Three sources: the host marker (/fun ... /funend), the detector (stunt signs seen twice within the onset window),
and the model's own declaration, which may only make Zeus do less and lasts at most `standdown_max_mind_s`.
"""
from __future__ import annotations


class StandDown:
    def __init__(self, a: dict):
        self.a = a
        self.standdown = None            # {"since", "source", "evidence"}
        self.fun_marker = None           # host /fun open (time) or None
        self.mind_sd = None              # (until, why) a stand-down the model declared (time-limited)
        self.funend_t = None

    def host_marker(self, kind: str, now: float):
        if kind == "fun":
            self.fun_marker, self.funend_t = now, None
        elif kind == "funend":
            self.fun_marker, self.funend_t = None, now

    def mind(self, now: float, for_s, why: str):
        """The model may choose to do less: a stand-down it declares lasts at most standdown_max_mind_s."""
        try:
            secs = max(0.0, min(float(for_s or 0), float(self.a["standdown_max_mind_s"])))
        except (TypeError, ValueError):
            secs = 0.0
        if secs:
            self.mind_sd = (now + secs, str(why or "")[:160])

    def update(self, w, now: float, phase: str):
        a = self.a
        if self.fun_marker is not None:
            self.standdown = {"since": self.fun_marker, "source": "host marker", "evidence": "/fun"}
            return self.standdown
        if self.funend_t is not None and now - self.funend_t < a["standdown_release_s"]:
            return self.standdown or {"since": self.funend_t, "source": "host marker", "evidence": "/funend (decaying)"}
        if self.mind_sd and now < self.mind_sd[0] and phase != "contact":
            return {"since": now, "source": "mind", "evidence": self.mind_sd[1]}
        recent = [s for s in w.signals if s[0] >= now - a["standdown_onset_s"]]
        if self.standdown and self.standdown["source"] == "detector":
            last_sign = max((s[0] for s in w.signals), default=0)
            if now - last_sign < a["standdown_release_s"]:
                return self.standdown
            self.standdown = None
            return None
        if self.standdown and self.standdown["source"] == "host marker":
            self.standdown = None
        if phase != "contact" and len(recent) >= 2:
            self.standdown = {"since": recent[0][0], "source": "detector", "evidence": recent[-1][1]}
            return self.standdown
        return None
