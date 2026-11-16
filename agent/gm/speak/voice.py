"""Voice (D6 §5): every player-facing line goes speech intent -> silence gate -> render -> post-check -> outbox.

HQ answers questions from HQ's knowledge only (gm.world.knowledge) with templated phrasings; Zeus answers requests
out of character with templated lines that state only what an action record supports. Unaddressed speech is never
answered. A dropped line is journaled with its reason."""
from __future__ import annotations

from gm.speak import postcheck
from gm.speak.render import Renderer
from gm.speak.silence import Silence


class Voice:
    def __init__(self, cfg: dict, outbox, knowledge, renderer: Renderer, rec=None, clock=None):
        self.cfg, self.outbox, self.kn, self.r, self.rec, self.clock = cfg, outbox, knowledge, renderer, rec, clock
        self.silence = Silence(cfg)

    def _drop(self, voice, text, why, purpose):
        if self.rec is not None:
            self.rec.write("speech_dropped", voice=voice, text=text, why=why, purpose=purpose)
        return {"dropped": why}

    def line(self, voice: str, text: str, purpose: str, reply: bool, asmt=None, kind: str = "", lane: str = "reply",
             backed_promise: bool = False, decision: str = "", to: str = ""):
        now = self.clock()
        ok, why = postcheck.check(voice, text, kind, backed_promise)
        if not ok:
            return self._drop(voice, text, f"post-check: {why}", purpose)
        why = self.silence.why_drop(voice, text, reply, asmt, now)
        if why:
            return self._drop(voice, text, f"silence: {why}", purpose)
        r = self.outbox.say(voice, text, purpose, lane=lane, decision=decision, to=to)
        if not isinstance(r, dict):
            self.silence.note(voice, text, reply, now)
        return r

    # ---------------------------------------------------------------- HQ
    def hq_answer(self, topic: str, about: str, purpose: str, asmt=None, decision: str = "", to: str = ""):
        now = self.clock()
        res = self.kn.lookup(topic or "enemy_presence", about or "", now)
        if topic in ("request_status", "task") and res["kind"] == "unknown":
            kind = "task" if topic == "task" else "status"
            text = self.r.pick("hq", kind) or "Copy. Nothing new from our side."
        else:
            text = self.r.hq_answer(res, about or "that area", now)
            kind = res["kind"]
        return self.line("hq", text, purpose, reply=True, asmt=asmt, kind=kind, decision=decision, to=to)

    def release_intel(self, what: str, where: str, source: str, purpose: str, asmt=None, decision: str = ""):
        now = self.clock()
        self.kn.add("released", now, content=what, place=where, source=source)
        text = (self.r.pick("hq", "intel") or "Be advised, {source}: {what} {where}.").format(
            source=source, what=what, where=f"near {where}" if where else "")
        return self.line("hq", " ".join(text.split()), purpose, reply=False, asmt=asmt, kind="intel", lane="deliberate",
                         decision=decision)

    # ---------------------------------------------------------------- Zeus
    def zeus(self, kind: str, purpose: str, reply: bool = True, asmt=None, decision: str = "", to: str = "", **fill):
        text = self.r.zeus(kind, **fill)
        if not text:
            return self._drop("zeus", "", f"no phrasing for {kind}", purpose)
        return self.line("zeus", text, purpose, reply=reply, asmt=asmt, kind=kind, decision=decision, to=to)

    # ---------------------------------------------------------------- what players report on the radio
    def player_report(self, who: str, text: str, channel: str, about: str = ""):
        if channel in ("side", "command", "group"):
            self.kn.add("player_report", self.clock(), content=text, place=about, source=who)
