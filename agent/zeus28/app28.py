"""V028 wiring on top of V027_SPUI: spread-out operations with leads (layout28 + ops28), the general's briefing, time of
day / stealth / undercover (approach28), and voice that is short, whole and heard only near the NPC (voice28)."""
from __future__ import annotations

from zeus5.runtime import cprint
from zeus27.app27 import Brain27
from zeus28 import approach28, ops28, voice28

V028_RULES = """

V028 - HOW OPERATIONS WORK NOW (these override anything above):
- An operation is SPREAD OUT: each objective is in its own town. It starts with LEADS the players choose between (e.g. a
  place to search, guarded - or a local to find and win over); either lead reveals the FINAL site, a building to clear room
  by room. When one lead is done the other becomes optional - don't push them to do both.
- Everything of the operation was placed by the controller and checked in the game. Don't build second copies of story
  things (the vehicle, the case, the informant): if players can't find one, give directions to the real one.
- Never complete a task yourself and never say the operation is over: the game completes tasks; the controller ends it.
- The general briefed the players: what HQ knows, today's goal, the leads, and their CHOICES: now or after dark, loud,
  quiet (stealth) or undercover. When they say how they want to go in, use op_approach (time and/or approach).
- Undercover players (civilian car, or civilian clothes with no weapon showing) are taken for civilians by the enemy until
  they fire or a checkpoint looks too closely - play along: checkpoints stop them, ask questions, wave them through.
- Diversions on the road STOP the players (a checkpoint, a roadblock, a herd, a breakdown) - they are not ambushes.
"""


class Brain28(Brain27):
    def system(self):
        return super().system() + V028_RULES

    def tools_for(self, trig: str) -> list:
        out = super().tools_for(trig)
        import zeus_v020 as z  # noqa: PLC0415
        if "op_approach" in z.T and "op_approach" not in out:
            out.append("op_approach")
        return out


def _dashboard(ctx):
    from zeus27 import dash27  # noqa: PLC0415
    orig = dash27.State.build
    if getattr(orig, "_v028", False):
        return

    def build(self):
        d = orig(self)
        d["version"] = "V028"
        v28 = self.ctx.get("v028") or {}
        ctl = self.ctx.get("controller")
        cur = ctl.store.current_op() if ctl is not None else None
        d["v028"] = {"approach": v28.get("approach") or {}, "leads": ((cur or {}).get("plan") or {}).get("leads") or [],
                     "budget": ((cur or {}).get("plan") or {}).get("budget") or {}}
        return d

    build._v028 = True
    dash27.State.build = build


def setup(ctx, cfg):
    v28 = ctx.setdefault("v028", {})
    ops28.install(ctx, cfg, v28)
    approach28.install(ctx, cfg, v28)
    link = ctx.get("voice_link")
    if link is not None:
        voice28.install(ctx, cfg, link)
    _dashboard(ctx)
    c = cfg.get("v028") or {}
    cprint("system", f"V028: spread-out ops (leads -> a building to clear, sites >= {int(c.get('min_site_gap_m', 800))} m apart) | "
                     f"one budget | the general's briefing | now / dusk / night, loud / stealth / undercover | NPC voices within "
                     f"{int(c.get('npc_voice_m', 10))} m | no ambush diversions | operation.json stays yours")
