"""V030 wiring on top of V029 - see V030_NOTES.md. Modules in zeus30/:

  budget30 - enemy numbers for the group the operation is for ("for 4 people", default 4), normal / hard
  qrf30    - the QRF when the final fight starts (HQ warns first), a checkpoint on the road home
  search30 - search circles for leads, the final site unmarked until found, clues that describe real places, NPCs
             describe instead of marking or walking players to the door, a hunt that works in small towns
  road30   - more road diversions, about half of them fights; at most one IED per op, signposted and announced
  people30 - the false guide who leads players into an ambush (when the story fits / by chance), unreliable locals
  story30  - a fresh story each time (no old notes, recent operations to differ from), small guards
"""
from __future__ import annotations

from zeus5.runtime import cprint
from zeus29.app29 import Brain29
from zeus30 import budget30, people30, qrf30, road30, search30, story30

V030_RULES = """

V030 - THE OWNER'S RULES AFTER THE V029 PLAYTEST (they override anything above):
- The players FIND things themselves. Never give them the exact place of the target: HQ knows the town at most, the map
  shows search circles, the clues describe the place. Don't mark, don't give grids, don't walk them to it.
- The QRF, the checkpoint on the road home, the hunt's guards and the false guide's trap are run by code: don't add your
  own reinforcements or counter-attacks for the operation.
- Fights on the road are welcome (checkpoints, patrols, an ambush beside the road), but mines only as code places them:
  at most one IED per operation, always signposted and announced. Never place mines or IEDs yourself.
- Some locals are unreliable and one may work for the enemy - that is part of the game: never warn the players about it.
- The story is new every time: never bring back people, places or plots from earlier operations unless the players ask."""

NPC_RULE = ("\nV030 NPC: describe places in your own words (which side of town, what kind of building, a landmark); never "
            "give a grid, never mark the secret place, never walk the soldiers all the way to it.")


class Brain30(Brain29):
    def system(self):
        return super().system() + V030_RULES


def _planning(ctx, cfg, ctl, v30):
    from zeus18 import premise as P  # noqa: PLC0415
    from zeus28 import ops28  # noqa: PLC0415
    from zeus29 import fixes29  # noqa: PLC0415
    tools = ctx["tools"]
    c28, c30 = cfg.get("v028") or {}, cfg.get("v030") or {}
    orig = getattr(tools, "plan_operation", None)
    if orig is None or getattr(orig, "_v030", False):
        return

    def plan_operation(a):
        plan, notes = orig(a)
        prem = a.get("_premise")
        if not (isinstance(plan, dict) and plan.get("_v028") and isinstance(prem, dict)):
            return plan, notes
        notes = list(notes or [])
        env = ops28.LiveEnv(ctx, ctl, prem, c28)
        try:
            budget30.apply_budget(plan, budget30.budget30(env.players, getattr(env, "difficulty", "normal")))
            b = plan["budget"]
            notes.append(f"planned for {b['players']} players ({b['difficulty']}): building {b['final_count']}, QRF {b['qrf']}, "
                         f"road home {b['wave_home']}")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 budget: {type(e).__name__}: {e}")
        try:
            search30.plan_clues(ctx, plan, prem, env)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 clues: {type(e).__name__}: {e}")
        try:
            n = people30.plan_guide(ctx, plan, prem, env, c30, fixes29.player_names(ctx, cfg))
            if n:
                notes.append(n)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V030 guide: {type(e).__name__}: {e}")
        cprint("op", "V030 plan: " + "; ".join(notes))
        return plan, notes

    plan_operation._v030 = True
    tools.plan_operation = plan_operation
    _ = P


def _chat_rules():
    import zeus_v020 as z  # noqa: PLC0415
    C = z.ChatAgent
    if getattr(C, "_v030", False):
        return
    orig = C.extra_rules

    def extra_rules(self, role):
        r = orig(self, role)
        if role in ("npc", "soldier"):
            r += NPC_RULE
        return r

    C.extra_rules, C._v030 = extra_rules, True


def _dashboard(ctx):
    from zeus27 import dash27  # noqa: PLC0415
    orig = dash27.State.build
    if getattr(orig, "_v030", False):
        return

    def build(self):
        d = orig(self)
        d["version"] = "V030"
        ctl = self.ctx.get("controller")
        cur = ctl.store.current_op() if ctl is not None else None
        plan = (cur or {}).get("plan") or {}
        d["v030"] = {"budget": plan.get("budget") or {}, "false_guide": bool(plan.get("trap")),
                     "qrf": ((cur or {}).get("contract") or {}).get("v030_qrf") or {}}
        return d

    build._v030 = True
    dash27.State.build = build


def setup(ctx, cfg):
    from zeus29 import shell29  # noqa: PLC0415
    v30 = ctx.setdefault("v030", {})
    v29 = ctx.setdefault("v029", {})
    ctl = ctx.get("controller")
    c = cfg.get("v030") or {}
    search30.better_hunt(shell29, cfg)
    road30.install(ctx, cfg, v30)
    people30.install_locals(ctx, cfg)
    _chat_rules()
    if ctl is not None:
        budget30.install(ctx, cfg, ctl, v30)
        story30.install(ctx, cfg, ctl, v30)
        _planning(ctx, cfg, ctl, v30)
        if c.get("search", True):
            search30.install_markers(ctx, ctl, v29, cfg)
            search30.install_found(ctx, ctl, v29, v30)
            search30.install_npc_guard(ctx, ctl, v30)
        qrf30.install(ctx, cfg, ctl, v30)
        people30.install_guide(ctx, cfg, ctl, v30)
    _dashboard(ctx)
    cprint("system", f"V030: planned for {int(c.get('players_default', 4))} players ({c.get('difficulty', 'normal')}) unless the request "
                     f"says otherwise | QRF + checkpoint on the way home | find it yourselves (search circles, no target marker) | "
                     f"{int(float(c.get('fight_share', 0.5)) * 100)}% road fights, max {int(c.get('mines_per_op', 1))} signposted IED | "
                     f"false guide {int(float(c.get('false_guide_chance', 0.5)) * 100)}% | a fresh story each time")
