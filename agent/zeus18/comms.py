"""V018 communications: an outbox with delivery receipts, and factual claims built from evidence.

* Every operational message is written to the store FIRST (state pending), then delivered by the dispatcher through the
  normal speech tools (radio / gm_say). The tool's answer is the receipt: "radio sent (n on net)" / "shown" = delivered,
  anything else is retried (3 attempts) and then marked failed - nothing is silently lost.
* Messages about the operation state are generated from ASSERTIONS that code checked (marker visible, transport landed,
  objective active...), with deterministic templates. The language models only phrase dialogue around them.
* ClaimGuard: a player-facing line that claims a marker / landing / readiness without the matching evidence is refused
  ("marker on your map" needs a verified marker of the current operation).
"""
from __future__ import annotations

import re
import threading
import time

DELIVERED = re.compile(r"^(radio sent|shown|ok|said|noted)", re.I)
MARKER_CLAIM = re.compile(r"\b(on (your|the) map|marked (it|on)|marker('s| is)? (up|on|placed|there)|i('ve| have) marked|map marker)\b", re.I)
LANDED_CLAIM = re.compile(r"\b(wheels down|on the deck|landed|touched down|on the ground at)\b", re.I)
READY_CLAIM = re.compile(r"\b(op(eration)?('s| is)? (ready|set up|all set|good to go|staged)|everything('s| is) (ready|in place|set up))\b", re.I)
NEGATION = re.compile(r"\b(not|no|isn'?t|aren'?t|won'?t|can'?t|couldn'?t|didn'?t|never|failed|yet)\b", re.I)


class Outbox:
    def __init__(self, ctx, store, log=None):
        self.ctx, self.store = ctx, store
        self.log = log or (lambda *a: None)
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def say(self, text, voice="hq", audience="all", request_id="", operation_id="", assertions=None) -> str:
        """Persist first, deliver second (the dispatcher thread, or flush())."""
        return self.store.add_message(audience, voice, str(text)[:380], request_id, operation_id, assertions)

    def _deliver(self, m) -> tuple[bool, str]:
        tools = self.ctx.get("tools")
        if tools is None:
            return False, "no tools"
        voice = m["voice"]
        try:
            if voice == "hq":
                out = tools.run("radio", {"message": m["text"]}, "comms18")
            elif voice == "hint":
                args = {"message": m["text"], "display": "hint"}
                if m["audience"] not in ("all", ""):
                    args["player"] = m["audience"]
                out = tools.run("gm_say", args, "comms18")
            else:
                args = {"message": m["text"], "display": "global"}
                if m["audience"] not in ("all", ""):
                    args["player"] = m["audience"]
                out = tools.run("gm_say", args, "comms18")
        except Exception as e:  # noqa: BLE001
            return False, f"error {e}"
        return bool(DELIVERED.match(str(out))), str(out)

    def flush(self) -> int:
        n = 0
        with self._lock:
            for m in self.store.pending_messages():
                ok, receipt = self._deliver(m)
                att = int(m["attempts"] or 0) + 1
                if ok:
                    self.store.set_message(m["id"], "delivered", receipt, att)
                    n += 1
                elif att >= 3:
                    self.store.set_message(m["id"], "failed", receipt, att)
                    self.log("warn", f"outbox: message {m['id']} NOT delivered after 3 tries: {receipt[:80]}")
                else:
                    self.store.set_message(m["id"], "pending", receipt, att)
        return n

    def run(self, every=1.0):
        while not self._stop.wait(every):
            try:
                self.flush()
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"outbox: {e}")

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="outbox18").start()

    def stop(self):
        self._stop.set()


class ClaimGuard:
    """Refuses player-facing claims that have no evidence. Returns None when fine, else the refusal text."""

    def __init__(self, ctx):
        self.ctx = ctx

    def check(self, text: str, who: str = "") -> str | None:
        if str(who).startswith(("comms18", "controller18")):
            return None                                # built from checked assertions already
        ctl = self.ctx.get("controller")
        if ctl is None:
            return None
        s = str(text)
        for sent in re.split(r"(?<=[.!?])\s+", s):
            if MARKER_CLAIM.search(sent) and not NEGATION.search(sent):
                ok = ctl.markers_verified()
                if not ok:
                    return ("REFUSED: no map marker of this operation is verified on the players' map right now. Don't say it is "
                            "marked - give the place in words (direction + distance from the player), or ask command to mark it.")
            if READY_CLAIM.search(sent) and not NEGATION.search(sent):
                st = ctl.state_name()
                if st not in ("READY", "ACTIVE"):
                    return (f"REFUSED: the operation is not ready (it is {st or 'not started'}). Say what is really happening: "
                            f"{ctl.status_line()}")
            if LANDED_CLAIM.search(sent) and not NEGATION.search(sent):
                if not ctl.transport_landed():
                    return "REFUSED: no transport is on the ground right now (no touchdown event). Say it is on its way / setting down."
        return None


def bearing_word(b: float) -> str:
    return ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"][int(round(b / 45.0)) % 8]


def where_text(pos, ref_pos, ref_name: str) -> str:
    """One snapshot, one reference: '320 m north-east of mahdi'."""
    import math  # noqa: PLC0415
    dx, dy = pos[0] - ref_pos[0], pos[1] - ref_pos[1]
    d = math.hypot(dx, dy)
    if d < 25:
        return f"right at {ref_name}"
    b = (math.degrees(math.atan2(dx, dy)) + 360) % 360
    return f"{int(round(d, -1)) if d >= 100 else int(d)} m {bearing_word(b)} of {ref_name}"


def stamp() -> str:
    return time.strftime("%H:%M")
