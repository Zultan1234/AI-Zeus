"""The outbox: the only creator of `speak` actions (ST-5). A line is delivered as an action through the executor
like any other; the gate's END done is its receipt. Only on that receipt is the line recorded as said (utterance)
and, for HQ, written into HQ's knowledge as `told`."""
from __future__ import annotations

from gm.desk import intents


class SpeechOutbox:
    def __init__(self, executor, rec=None, knowledge=None, clock=None, memory=None):
        self.ex, self.rec, self.kn, self.clock = executor, rec, knowledge, clock
        self.memory = memory              # gm.world.players.PlayerMemory: delivered replies go into the player's history
        self.pending: dict = {}           # action id -> (voice, text)
        self.delivered: list = []

    def say(self, voice: str, text: str, purpose: str, lane: str = "reply", decision: str = "", to: str = ""):
        channel = {"hq": "side", "zeus": "global"}.get(voice, "admin")
        it = intents.make("speak", purpose, lane, decision=decision, by="speak", voice=voice, channel=channel, text=text)
        r = self.ex.submit(it)
        if not isinstance(r, dict):
            self.pending[r.id] = (voice, text, to)
            if self.rec is not None:
                self.rec.write("speech_intent", id=r.id, voice=voice, text=text, purpose=purpose, lane=lane)
        elif self.rec is not None:
            self.rec.write("speech_dropped", voice=voice, text=text, purpose=purpose, why=r.get("refused") or "duplicate")
        return r

    def admin_line(self, text: str, purpose: str):
        return self.say("admin", text, purpose, lane="selftest")

    def on_terminal(self, r):
        p = self.pending.pop(r.id, None)
        if p is None:
            return
        voice, text, to = p
        if r.state == "committed" and to and self.memory is not None:
            self.memory.reply(to, voice, text)
        if r.state == "committed":
            self.delivered = (self.delivered + [(self.clock() if self.clock else 0, voice, text)])[-100:]
            if self.rec is not None:
                self.rec.write("utterance", id=r.id, voice=voice, text=text)
            if voice == "hq" and self.kn is not None:
                self.kn.add("told", self.clock() if self.clock else 0, topic="told", content=text, source="HQ")
        elif self.rec is not None:
            self.rec.write("speech_dropped", id=r.id, voice=voice, text=text, why=f"action {r.state}")
