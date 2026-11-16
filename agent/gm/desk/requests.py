"""Chat addressed to HQ or Zeus, and requests (moved from V020P curator/desk.py, unchanged).

A vehicle at base: spawn at the motor pool, then say where it is. A vehicle elsewhere: the model weighs the need
(owner, 2026-11-15); while the model is busy or off, a short no. Anything else: "cannot do that in this build".
A question to HQ is answered from HQ's knowledge (the answer itself is written in WP5).
"""
from __future__ import annotations

from gm.desk.decisions import done, record


def on_interpretation(desk, line: dict, interp: dict, asmt: dict, w, now: float):
    """A decision record when the line is addressed to HQ or Zeus with enough confidence; None otherwise."""
    if interp.get("error"):
        return None
    a = interp.get("addressee")
    if a not in ("hq", "zeus"):
        return None
    rec = record(desk, f"addressed_{a}", asmt, now)
    rec.update(line={"who": line.get("who"), "text": line.get("text"), "channel": line.get("channel")},
               interpretation={k: interp.get(k) for k in ("act", "topic", "about", "request_kind", "mood", "confidence")})
    if (interp.get("confidence") or 0) < desk.cfg["mind"]["interpret_confidence"]:
        rec.update(outcome="HOLD", decided_by="policy",
                   reason=f"interpretation confidence {interp.get('confidence')} below "
                          f"{desk.cfg['mind']['interpret_confidence']}: nothing is said")
        return done(desk, rec)
    if interp.get("act") == "request":
        kind = interp.get("request_kind")
        if kind == "vehicle" and asmt["phase"] == "staging":
            intents = [{"verb": "spawn_vehicle", "at": "motor_pool", "purpose": "requested vehicle",
                        "what": str(line.get("text") or ""), "who": str(line.get("who") or "")},     # V021: the words decide
                       {"verb": "speak", "voice": "zeus", "reply": True, "purpose": "say where it is, after it exists"}]
            rec.update(outcome="ACT", decided_by="policy (request rule)", intents=intents,
                       reason="vehicle requested at base: spawn at the motor pool, then say where it is",
                       result="shadow: not executed")
        elif kind in ("other", "support") and desk.mind and desk.in_flight is None:
            # V021 (owner 2026-11-16): heal me, make it night, an ammo box, a mission... the model weighs it
            desk.in_flight = rec["id"]
            desk.last_call = now
            rec["trigger"] = "request_other"
            rec.update(outcome="PENDING", decided_by="mind", reason=f"request '{kind}': asking the model")
            return rec
        elif kind == "vehicle" and desk.mind and desk.in_flight is None:
            # owner 2026-11-15: not black or white; the model weighs the need (e.g. their transport was destroyed)
            desk.in_flight = rec["id"]
            desk.last_call = now
            rec["trigger"] = "request_vehicle_field"
            rec.update(outcome="PENDING", decided_by="mind", reason="vehicle requested away from base: asking the model")
            return rec                               # not final: `finish` completes it
        elif kind == "vehicle":
            rec.update(outcome="SPEAK", decided_by="policy (request rule)",
                       intents=[{"verb": "speak", "voice": "zeus", "reply": True,
                                 "purpose": "short no: not possible right now (no unasked alternatives)"}],
                       reason="vehicle requested away from base while the model is busy or off: a short no",
                       result="shadow: not said")
        else:
            rec.update(outcome="SPEAK", decided_by="policy (request rule)",
                       intents=[{"verb": "speak", "voice": "zeus", "reply": True,
                                 "purpose": "cannot do that in this build"}],
                       reason=f"request '{kind}' is not available in this build", result="shadow: not said")
        return done(desk, rec)
    if a == "hq":
        rec.update(outcome="SPEAK", decided_by="policy (reply rule)",
                   intents=[{"verb": "speak", "voice": "hq", "reply": True, "answers": interp.get("topic"),
                             "about": interp.get("about")}],
                   reason=f"answer HQ {interp.get('act')} about {interp.get('topic')} from HQ's knowledge (P4)",
                   result="shadow: not said")
    else:
        rec.update(outcome="SPEAK", decided_by="policy (reply rule)",
                   intents=[{"verb": "speak", "voice": "zeus", "reply": True, "answers": interp.get("act")}],
                   reason=f"one out-of-character reply to a {interp.get('act')} (P4 writes it)",
                   result="shadow: not said")
    return done(desk, rec)
