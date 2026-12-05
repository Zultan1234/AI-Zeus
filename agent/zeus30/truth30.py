"""V030 review fix (5 Dec 2026): "placed down" is not "dead".

Found in the trace of the 5 Dec setup-video session (docs/data/traces/):
    22:47:27 Zeus: "Second offroad's down in front of you on clear ground, empty and ready."
    -> REFUSED by the truth check: the registry has Offroad (V29) still ALIVE. Don't call it down ...
    22:47:42 Zeus: "Second .50 cal's down near you - tripod and all."
    -> REFUSED by the truth check: the registry has Mk30 HMG .50 (V30) still ALIVE ...
The V012/V013 dead-claim pattern reads "<name>'s down" as "destroyed". Followed by a place ("down in front of you",
"down near you", "down 10 m south of you") it means "placed". Both true lines were blocked, so the player was told nothing.

The fix only re-reads a DEAD-claim refusal: steps 1-2 of the gate (enemy claims, landing claims) already passed on the
original text, and the "landed" check is untouched (a helicopter "down on the LZ" is still checked by step 2).
"""
from __future__ import annotations

import re

PLACED = re.compile(r"\bdown(?=\s+(?:in front|near|next to|beside|by|behind|here|there|at the|on the|on clear|on open|"
                    r"to the|\d+\s*(?:m|metres|meters)\b))", re.I)
DEAD_REFUSAL = "still ALIVE. Don't call it down"


def placed_not_dead(text: str) -> str:
    """Rewrite 'X's down in front of you' as 'X's placed in front of you' for the dead-claim check only."""
    return PLACED.sub("placed", str(text or ""))


def install(ctx) -> bool:
    gate = ctx.get("truth")
    if gate is None or getattr(gate, "_v030_placed", False):
        return False
    inner = gate.check

    def check(role, text, player=""):
        out = inner(role, text, player)
        if out and DEAD_REFUSAL in out:
            fixed = placed_not_dead(text)
            if fixed != text:
                return inner(role, fixed, player)
        return out

    gate.check = check
    gate._v030_placed = True
    return True
