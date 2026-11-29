"""V029 wiring on top of V028 - see V029_NOTES.md. Every part is a small module in zeus29/:

  fixes29  - the director crash, NPCs never named like a player, no automatic decoration, voice cutting, NPC hearing
             fallback, NPC honesty, no local words from soldiers
  design29 - places named only from what is measured, short task markers (merged, off town names), the hostage inside
             the cleared building, a diversion on every journey
  shell29  - the hunt: three possible places, the target at the last one checked, a getaway car
  brief29  - the commander in the barracks: waits for everyone, briefs in person, takes questions and choices, "move out"
  radio29  - TFAR: HQ hears only radio calls on the HQ net
  flow29   - one way to start an operation
  ace29    - ACE (only when ACE is loaded): unconscious is not dead, ACE heal, zip-tied hostages, prisoners, actions, IEDs
"""
from __future__ import annotations

from zeus5.runtime import cprint
from zeus28.app28 import Brain28
from zeus29 import ace29, brief29, design29, fixes29, flow29, radio29, shell29

V029_RULES = """

V029 - THE OWNER'S RULES AFTER THE V028 PLAYTEST (they override anything above):
- PLACES: name a place only by its town, a direction and the building type you were given ("the 2-storey house, north side
  of Kalithea"). Never give a building a use the game doesn't have (warehouse, shed, docks, bakery...) unless it is listed.
- THE HUNT: the target of an operation can be in one of several marked places ("?"). Code decides where he is: never say
  or hint which one. Two places are checked, the third is it.
- THE BRIEFING is given in person by the commander in the barracks. Until the players say "move out" the operation has not
  started: don't brief them on the radio, don't push them to leave.
- NPCs can only talk, follow, lead the way, wait, and get in or out of a vehicle. They never claim anything else (taking a
  weapon, driving, shooting, carrying).
- One operation at a time: while a plan waits for "go" or one is running, never request another.
- Diversions on the road are there to be lived: let them play out, don't explain them."""

NPC_RULE = ("\nV029 NPC: you can only talk, follow, lead the way, wait, and get in or out of a vehicle with the players. Never say "
            "you take, pick up, grab, carry, drive, shoot or hand over anything - say you can't, or offer what you can do. "
            "Never invent a building's use; name places by town and direction.")


class Brain29(Brain28):
    def system(self):
        s = super().system() + V029_RULES
        ace = (self.ctx.get("v029") or {}).get("ace") or {}
        if ace.get("on"):
            s += ace29.ACE_RULE
        return s


# ====================================================================== planning: the hunt, task names, place words
def _planning(ctx, cfg, ctl, v29):
    from zeus28 import ops28  # noqa: PLC0415
    tools = ctx["tools"]
    c28, c29 = cfg.get("v028") or {}, cfg.get("v029") or {}
    orig = getattr(tools, "plan_operation", None)
    if orig is None or getattr(orig, "_v029", False):
        return

    def plan_operation(a):
        plan, notes = orig(a)
        prem = a.get("_premise")
        if not (isinstance(plan, dict) and plan.get("_v028") and isinstance(prem, dict)):
            return plan, notes
        notes = list(notes or [])
        try:
            notes += shell29.plan_shell(plan, prem, ops28.LiveEnv(ctx, ctl, prem, c28), c29)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 hunt plan: {type(e).__name__}: {e}")
        try:
            apply_names(ctx, plan, prem)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 names: {type(e).__name__}: {e}")
        if notes:
            cprint("op", "V029 plan: " + "; ".join(notes))
        return plan, notes

    plan_operation._v029 = True
    tools.plan_operation = plan_operation
    orig_graph = ctl._store_graph

    def store_graph(oid, plan, prem):
        r = orig_graph(oid, plan, prem)
        if isinstance(plan, dict) and plan.get("_v028"):
            try:
                tag_graph(ctl, oid, plan, prem)
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V029 tags: {e}")
        return r

    ctl._store_graph = store_graph


def apply_names(ctx, plan, prem):
    """True task names from the measured sites; the premise and the story scrubbed of invented building uses."""
    names = design29.task_names(prem, plan)
    for o in prem.get("objectives") or []:
        if o.get("id") in names:
            o["intent"] = names[o["id"]]
    for ph in plan.get("phases") or []:
        for e in ph.get("elements") or []:
            if e.get("type") == "objective" and e.get("_for") in names:
                e["name"] = names[e["_for"]][:60]
    for ld in plan.get("leads") or []:
        if ld.get("id") in names:
            ld["intent"] = names[ld["id"]]
    feats = []
    mf = (ctx.get("v022") or {}).get("features")
    for v in (plan.get("sites") or {}).values():
        try:
            feats += list(mf.has(v.get("town"))) if mf is not None else []
        except Exception:                                  # noqa: BLE001
            pass
    allowed = design29.allowed_nouns(plan, feats)
    n = design29.scrub_premise(prem, allowed)
    for k in ("story", "briefing"):
        if isinstance(plan.get(k), str):
            plan[k] = design29.scrub(plan[k], allowed)
    if n:
        cprint("op", f"V029: {n} invented building use(s) taken out of the story (only real places are named)")


def tag_graph(ctl, oid, plan, prem):
    from zeus28.ops28 import update_obj  # noqa: PLC0415
    leads = [ld["id"] for ld in plan.get("leads") or []]
    raw = {o["id"]: o for o in prem.get("objectives") or []}
    sh = plan.get("shell") or {}
    for o in ctl.store.objectives(oid):
        info = dict(o.get("info") or {})
        if o["id"] in leads and len(leads) > 1:
            i = leads.index(o["id"])
            info["tag"] = design29.lead_tag("AB"[i] if i < 2 else str(i + 1), (plan.get("sites") or {}).get(o["id"]) or {}, raw.get(o["id"]) or {})
        if sh and o["id"] == sh.get("final"):
            info["shell"] = True
        if info != (o.get("info") or {}):
            o["info"] = info
            update_obj(ctl.store, oid, o)


# ====================================================================== voice in: the room first, then the radio
def _voice_in(ctx, link, v29):
    cmd = v29.get("commander")
    if link is None or cmd is None or getattr(link, "_v029_room", False):
        return
    inner = link.heard

    def heard(ts_name, text, secs=0.0):
        player = link.player_name(ts_name)
        if cmd.handle(player, text, "voice"):
            cprint("chat", f"V029 voice {player} -> {cmd.name} (in the room): \"{str(text)[:100]}\"")
            link.heard_log.append({"t": __import__("time").time(), "player": player, "text": str(text)[:300], "route": "commander",
                                   "secs": round(float(secs or 0), 1)})
            return {"route": "commander", "player": player}
        return inner(ts_name, text, secs)

    link.heard, link._v029_room = heard, True


def _premise_rules():
    from zeus18 import premise as P  # noqa: PLC0415
    from zeus22 import planner  # noqa: PLC0415
    if design29.PREMISE_RULE not in P.PREMISE_SYS:
        P.PREMISE_SYS += design29.PREMISE_RULE
        P.REVISE_SYS = P.PREMISE_SYS + "\nYou get the previous idea and the admin's change request: return the full revised JSON."
    if design29.PREMISE_RULE not in planner.EVENTS_SYS:
        planner.EVENTS_SYS += design29.PREMISE_RULE


def _chat_rules():
    import zeus_v020 as z  # noqa: PLC0415
    C = z.ChatAgent
    if getattr(C, "_v029", False):
        return
    orig = C.extra_rules

    def extra_rules(self, role):
        r = orig(self, role)
        if role in ("npc", "soldier"):
            r += NPC_RULE
        return r

    C.extra_rules, C._v029 = extra_rules, True


def _dashboard(ctx):
    from zeus27 import dash27  # noqa: PLC0415
    orig = dash27.State.build
    if getattr(orig, "_v029", False):
        return

    def build(self):
        d = orig(self)
        d["version"] = "V029"
        v29 = self.ctx.get("v029") or {}
        radio = v29.get("radio")
        d["v029"] = {"ace": (v29.get("ace") or {}), "tfar": bool(radio is not None and radio.active()),
                     "briefing": (v29.get("commander").stage() if v29.get("commander") is not None else "")}
        return d

    build._v029 = True
    dash27.State.build = build


def setup(ctx, cfg):
    v29 = ctx.setdefault("v029", {})
    ctl = ctx.get("controller")
    link = ctx.get("voice_link")
    fixes29.install_runner(ctx)
    fixes29.install_names(ctx, cfg)
    fixes29.install_decor(ctx, cfg)
    fixes29.install_npc_lines(ctx, cfg)
    if link is not None:
        fixes29.install_voice(ctx, cfg, link)
        fixes29.install_hearing(ctx, cfg)
    _premise_rules()
    _chat_rules()
    design29.install_diversions(cfg)
    radio29.install(ctx, cfg, link, v29)
    if ctl is not None:
        _planning(ctx, cfg, ctl, v29)
        design29.install_hostage_building(ctx, ctl)
        shell29.install(ctx, cfg, ctl, v29)
        design29.install_markers(ctx, ctl, v29)
        brief29.install(ctx, cfg, ctl, v29)
        flow29.install(ctx, cfg, ctl)
        ace29.install(ctx, cfg, ctl, v29)
    _voice_in(ctx, link, v29)
    _dashboard(ctx)
    c = cfg.get("v029") or {}
    t = c.get("tfar") or {}
    cprint("system", "V029: director fixed | the commander briefs in the barracks ('move out' starts the op) | the hunt: "
                     f"{int(c.get('shell_places', 3))} possible places, he is at the last one checked | short markers | "
                     f"TFAR: HQ hears radio calls only ({'any LR' if t.get('hq_lr_any', True) else 'no LR'}"
                     f"{', SR ' + ','.join(map(str, t.get('hq_freqs'))) if t.get('hq_freqs') else ''}) | ACE when loaded | one op path | "
                     "no player names for NPCs")
