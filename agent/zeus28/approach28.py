"""V028 HOW THE PLAYERS GO IN: time of day, loud / stealth / undercover (owner: "choices - at night, at another time,
stealth where the AI is less aware, undercover in a civilian car").

op_approach (HQ and the director have it): time = now | dawn | morning | noon | dusk | night (the clock jumps, only while
the players are still at HQ), approach = loud | stealth | undercover.

In the game (aizeus28.sqf):
  * night and stealth make every AI spot less (spotDistance x0.6 each, on top of the human-like aim of V026); stealth
    also starts enemy groups relaxed (SAFE) - they wake up the normal way, by seeing or hearing something;
  * undercover: a player in a civilian vehicle, or on foot in civilian clothes with no weapon showing, is not shot at
    (setCaptive) - until he fires (90 s), or an enemy at a checkpoint takes a close look (a small chance each moment,
    higher in a uniform). He gets a hint when his cover is on / blown;
  * in stealth / undercover the V012 commander does not send hidden groups to ambush the players' path.
"""
from __future__ import annotations

import math
import types

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

TIMES = ["now", "dawn", "morning", "noon", "dusk", "night"]
APPROACHES = ["loud", "stealth", "undercover"]
OP_APPROACH = {"description": "How the players go in, when they choose it (the general's briefing asks them): time = now | dawn | "
                              "morning | noon | dusk | night (the clock jumps - only while the players are still at HQ before "
                              "the first objective), approach = loud | stealth (the enemy is less aware, relaxed) | undercover "
                              "(civilian car or civilian clothes, no weapon showing: not shot at until they give themselves "
                              "away). Use it when a player says so ('we go at night', 'let's go quiet').",
               "input_schema": {"type": "object", "properties": {
                   "time": {"type": "string", "enum": TIMES}, "approach": {"type": "string", "enum": APPROACHES},
                   "player": {"type": "string"}}, "required": []}}


def install(ctx, cfg, v28):
    import zeus_v020 as z  # noqa: PLC0415
    c28 = cfg.get("v028") or {}
    z.T["op_approach"] = OP_APPROACH
    if "op_approach" not in z.ROLE_TOOLS["hq"]:
        z.ROLE_TOOLS["hq"].append("op_approach")
    tools = ctx["tools"]
    state = v28.setdefault("approach", {"time": "now", "approach": "loud", "changed": 0})

    def t_op_approach(self, a, who):
        return set_approach(ctx, c28, state, a)

    setattr(tools, "t_op_approach", types.MethodType(t_op_approach, tools))
    _commander(ctx, state)


def at_hq(ctx, ctl) -> tuple[bool, str]:
    st = ctx.get("state")
    hq = ctl._hq() if ctl is not None else None
    if st is None or not hq:
        return True, ""
    far = [p["name"] for p in st.players() if p.get("pos") and math.dist(p["pos"][:2], hq[:2]) > 600]
    if far:
        return False, f"{', '.join(far[:3])} already left HQ"
    cur = ctl.store.current_op() if ctl is not None else None
    if cur and any(o["status"] == "done" for o in ctl.store.objectives(cur["id"])):
        return False, "the operation is already under way"
    return True, ""


def set_approach(ctx, c28, state, a) -> str:
    tools = ctx["tools"]
    ctl = ctx.get("controller")
    out = []
    when = str(a.get("time") or "").lower()
    how = str(a.get("approach") or "").lower()
    if not when and not how:
        return "INVALID: say a time and/or an approach"
    if when and when != "now":
        if when not in TIMES:
            return f"INVALID: time must be one of {TIMES}"
        ok, why = at_hq(ctx, ctl)
        if not ok:
            out.append(f"time NOT changed ({why}) - the clock only jumps before they set off")
        else:
            r = tools._q(f"[{sqv(when)}] call AIZ28_fnc_setTime", timeout=10)
            if isinstance(r, dict) and r.get("ok"):
                state["time"] = when
                out.append(f"time is now {r.get('clock')} ({when}){' - dark: the enemy sees less' if r.get('dark') else ''}")
            else:
                out.append(f"FAILED to change the time: {r}")
    if how:
        if how not in APPROACHES:
            return f"INVALID: approach must be one of {APPROACHES}"
        uc = bool(c28.get("undercover", True))
        r = tools._q(f"[{'true' if how == 'stealth' else 'false'}, {'true' if uc else 'false'}] call AIZ28_fnc_approach", timeout=8)
        if isinstance(r, dict) and r.get("ok"):
            state["approach"] = how
            out.append({"loud": "approach: loud - the enemy is alert as usual",
                        "stealth": "approach: stealth - enemy groups start relaxed and spot less; they wake up when they see or hear you",
                        "undercover": "approach: undercover - in a civilian car, or civilian clothes with no weapon showing, you are not "
                                      "shot at until you fire or a checkpoint looks too closely"}[how])
        else:
            out.append(f"FAILED to set the approach: {r}")
    import time as _t  # noqa: PLC0415
    state["changed"] = _t.time()
    cprint("op", "V028 approach: " + "; ".join(out))
    return "; ".join(out)


def _commander(ctx, state):
    """No pre-emptive ambushes on a quiet approach."""
    try:
        from zeus12 import commander  # noqa: PLC0415
    except Exception:                                      # noqa: BLE001
        return
    orig = commander.choose
    if getattr(orig, "_v028", False):
        return

    def choose(g, sits, *a, **k):
        play, target, why = orig(g, sits, *a, **k)
        if play == "ambush" and state.get("approach") in ("stealth", "undercover"):
            return None, None, f"{state['approach']} approach: no pre-emptive ambush"
        return play, target, why

    choose._v028 = True
    commander.choose = choose
