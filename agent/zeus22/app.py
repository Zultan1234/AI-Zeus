"""V022 wiring: run V020's application with the one brain, the operation file, the plan and HQ's knowledge.

setup(ctx, cfg) runs right after V020's build():
  * the twist deck and the request shortcut are removed (the brain decides; planned events replace random twists);
  * operation.json, player memory, HQ knowledge, the speech guard and the new tools are installed;
  * a monitor thread starts the planned events when the operation goes live and stops them when it ends.
console(ctx, text) handles the V022 console commands (all under /op so V020's console loop needs no change).
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from zeus5.runtime import ROOT, cprint
from zeus22 import guard
from zeus22.events import EventRunner
from zeus22.hq import HQKnowledge
from zeus22.opfile import OperationFile, Plan
from zeus22.players import PlayerMemory

LIVE = ("ACTIVE",)
ENDED = ("DEBRIEF", "DONE", "FAILED", "CANCELLED", "ENDED", "CLOSED")


def setup(ctx, cfg):
    v = {}
    ctx["v022"] = v
    ctx["cfg_ref"] = cfg
    for k in ("twists", "shortcut"):
        if ctx.get(k) is not None:
            ctx[k] = None
            cprint("system", f"V022: {k} off (the brain decides; planned events replace the random twist deck)")
    v22c = cfg.get("v022") or {}
    v["opfile"] = OperationFile(ROOT / str(v22c.get("operation_file") or "operation.json"))
    for p in v["opfile"].problems:
        cprint("warn", p)
    v["players"] = PlayerMemory(ROOT / "memory" / "players", session=time.strftime("%Y%m%d_%H%M"))
    v["hq"] = HQKnowledge(intel_per_hour=int(v22c.get("intel_per_hour", 4)),
                          sources=v["opfile"].data.get("hq_intel_sources"))
    v["hq"].reset(_briefing_facts(v["opfile"]))
    pp = v["opfile"].plan_path()
    v["plan"] = Plan(pp) if pp.exists() else None
    v["events"] = None
    guard.install(ctx, cfg, v)
    _patch_controller(ctx)
    threading.Thread(target=_monitor, args=(ctx, cfg), daemon=True, name="v022-monitor").start()
    cprint("system", f"V022: one brain | operation file {v['opfile'].path.name}: {v['opfile'].data.get('name')} | plan "
                     f"{pp.name if v['plan'] else 'not made yet (/op plan)'}")
    return v


def _briefing_facts(op) -> list:
    b = op.briefing
    return [f"Briefing: {b}"] if b else []


def _patch_controller(ctx):
    """A plan file's design is used as is (no new designer call): the same operation on every try."""
    ctl = ctx.get("controller")
    if ctl is None:
        return
    orig = ctl._step_planning

    def step_planning(op):
        c = op["contract"]
        design = (c.get("premise") or {}).get("_design")
        if design and not c.get("plan_raw"):
            c["plan_raw"], c["plan_warnings"] = design, ["from the plan file"]
        return orig(op)

    ctl._step_planning = step_planning
    orig_chat = ctl.handle_chat

    def handle_chat(who, text, channel):
        """"Start the op" in chat runs the plan file (when there is one) instead of drafting a new operation."""
        from zeus18 import premise as P  # noqa: PLC0415
        v = ctx.get("v022") or {}
        if P.is_op_request(text) and v.get("opfile") is not None and v["opfile"].plan_path().exists():
            cur = ctl.store.current_op()
            if not cur or cur["state"] in ENDED:
                r = start_op(ctx)
                cprint("op", f"V022: {who} asked for the operation -> {r}")
                return "starting the planned operation"
        return orig_chat(who, text, channel)

    ctl.handle_chat = handle_chat


def _objectives(ctx):
    ctl = ctx.get("controller")
    cur = ctl.store.current_op() if ctl is not None else None
    if not cur:
        return {}
    return {str(o["id"]): o["status"] for o in ctl.store.objectives(cur["id"])}


def _monitor(ctx, cfg):
    v = ctx["v022"]
    ctl = ctx.get("controller")
    while True:
        time.sleep(2)
        try:
            cur = ctl.store.current_op() if ctl is not None else None
            st = (cur or {}).get("state", "")
            r = v.get("events")
            if st in LIVE and (r is None or not r.running) and v.get("plan") is not None and v.get("started_from_plan"):
                r = EventRunner(v["plan"], ctx["state"], lambda t: ctx["director"].push_internal(t),
                                objectives=lambda: _objectives(ctx),
                                gap_s=float((cfg.get("v022") or {}).get("event_gap_s", 240)), log=cprint)
                r.start()
                v["events"] = r
                if not v["plan"].data.get("design") and (cur.get("contract") or {}).get("plan_raw"):
                    v["plan"].data["design"] = cur["contract"]["plan_raw"]       # the next try builds the same thing
                    v["plan"].save()
                    cprint("op", "V022: this run's design saved into the plan file (next try is the same operation)")
                v["hq"].reset(_briefing_facts(v["opfile"]) + v["plan"].hq_knows)
                cprint("op", f"V022: operation live - {len(v['plan'].events)} planned events armed")
            elif r is not None and r.running and (not cur or st in ENDED):
                r.stop()
                v["plan"].save()
                cprint("op", "V022: operation ended - planned events stopped; results saved in the plan file")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V022 monitor: {e}")


def start_op(ctx) -> str:
    v = ctx["v022"]
    ctl = ctx.get("controller")
    if ctl is None:
        return "operation controller off"
    v["opfile"].load()
    pp = v["opfile"].plan_path()
    if not pp.exists():
        return f"no plan yet ({pp.name}): /op plan makes it from operation.json"
    plan = Plan(pp)
    v["plan"] = plan
    cur = ctl.store.current_op()
    if cur and cur["state"] not in ENDED:
        return f"an operation is already {cur['state']}: /op cancel first"
    prem = dict(plan.data.get("premise") or {})
    if plan.data.get("design"):
        prem["_design"] = plan.data["design"]
    v["started_from_plan"] = True
    rid, ack = ctl.request(f"operation file {pp.name}", "operator", "console", "file", premise=prem, approved=True)
    return f"{rid}: {ack} (from {pp.name}; events start when it is live)"


def console(ctx, text) -> str | None:
    """/op plan | start | events | event <id> | brief | hq | behavior | file. None = not a V022 command."""
    parts = text.split()
    sub = parts[1].lower() if len(parts) > 1 else ""
    v = ctx.get("v022") or {}
    if sub == "plan":
        from zeus22.planner import Planner  # noqa: PLC0415
        keep = len(parts) > 2 and parts[2].lower() in ("events", "keep")
        v["opfile"].load()

        def work():
            ok, msg = Planner(ctx, ctx["cfg_ref"], v["opfile"], log=cprint).make(keep_premise=keep)
            if ok:
                v["plan"] = Plan(v["opfile"].plan_path())
            cprint("op", msg)
        threading.Thread(target=work, daemon=True, name="v022-plan").start()
        return "planning from operation.json (1-3 minutes; the game must be running)..."
    if sub == "start":
        return start_op(ctx)
    if sub == "events":
        r = v.get("events")
        if r is not None:
            return r.status()
        p = v.get("plan")
        return ("plan not live; events: " + "; ".join(f"{e.get('id')} {e.get('kind')}: {str(e.get('what'))[:60]}"
                                                       for e in p.events)) if p else "no plan"
    if sub == "event" and len(parts) > 2:
        r = v.get("events")
        if r is None or not r.running:
            return "no plan running"
        e = next((e for e in r.plan.events if str(e.get("id")).lower() == parts[2].lower()), None)
        if e is None:
            return f"no event {parts[2]}"
        r.fire(e, by="operator")
        return f"event {e.get('id')} handed to the brain"
    if sub in ("brief", "briefing"):
        return v["opfile"].load() and v["opfile"].briefing
    if sub == "hq":
        return "HQ knows:\n" + v["hq"].view()
    if sub in ("behavior", "behaviour"):
        return v["opfile"].load() and v["opfile"].behavior
    if sub == "file":
        v["opfile"].load()
        v["hq"].sources = [str(s) for s in v["opfile"].data.get("hq_intel_sources") or v["hq"].sources]
        return f"operation.json reloaded: {v['opfile'].data.get('name')}"
    if sub == "brain":
        b = ctx.get("director")
        return f"brain: {getattr(b, 'busy_with', '') or 'idle'}; turns {getattr(b, 'cycles', {})}"
    return None
