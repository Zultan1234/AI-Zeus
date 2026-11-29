"""V029 ONE WAY TO START AN OPERATION (V028 playtest: the dashboard's "create a mission" made a plan file, then "/go"
went to the director as an order, the director asked for a SECOND operation with a new premise, and that one ran).

Now: "create a mission" (dashboard, chat or console) -> ONE plan, shown as an idea -> "go" / "/go" / "go start the op" /
"/op start" starts THAT plan. While a plan waits for go, or an operation is live, nobody (the director, HQ, Zeus) can
request another one - they are told to say go or cancel.
"""
from __future__ import annotations

import re

from zeus5.runtime import cprint

PREFIX = re.compile(r"^\s*[/@!]+\s*(zeus\b\s*)?", re.I)
GO_LIKE = re.compile(r"^\s*(go|go ahead|go start( the)? op(eration)?|start( it| the op(eration)?)?|launch( it)?|op start|run it|do it)\b[\s!.]*$",
                     re.I)
ENDED = ("FAILED", "CANCELLED", "DONE", "ENDED", "DEBRIEF", "CLOSED", "ARCHIVED")


def clean_go(text: str) -> str:
    """'/go', '/op start', '@zeus go' -> 'go'. Anything else is returned unchanged."""
    t = str(text or "")
    s = PREFIX.sub("", t).strip()
    s2 = re.sub(r"^op\s+start\b", "go", s, flags=re.I)
    if GO_LIKE.match(s2):
        return "go" if s2.lower().startswith(("op start", "go", "start", "launch", "run", "do")) else s2
    return t


def waiting(ctx) -> str:
    v = ctx.get("v022") or {}
    if v.get("planning"):
        return "an operation is being planned right now"
    if v.get("awaiting_go"):
        plan = v.get("plan")
        title = ((getattr(plan, "data", None) or {}).get("premise") or {}).get("title") if plan is not None else ""
        return f"the operation plan '{title or 'the new operation'}' is waiting for go"
    return ""


def install(ctx, cfg, ctl):
    orig_chat = ctl.handle_chat
    if not getattr(orig_chat, "_v029", False):
        def handle_chat(who, text, channel):
            t = clean_go(text)
            if t != text:
                cprint("op", f"V029: '{str(text)[:30]}' from {who} read as 'go'")
            return orig_chat(who, t, channel)

        handle_chat._v029 = True
        ctl.handle_chat = handle_chat
    tools = ctx["tools"]
    if getattr(tools, "_v029_flow", False):
        return
    inner = tools.run

    def run(name, args, agent_name="director"):
        if name == "request_operation" and agent_name not in ("controller18", "operator", "console"):
            why = waiting(ctx)
            cur = ctl.store.current_op()
            if not why and cur and cur.get("state") not in ENDED:
                why = f"{cur.get('name') or 'an operation'} is {str(cur.get('state')).lower()}"
            if why:
                msg = (f"REFUSED: {why} - don't request another one. If someone said go, it is handled already; otherwise tell them "
                       f"to say 'go' to start it (or 'cancel').")
                cprint("warn", f"V029 one op at a time: {msg[:140]}")
                return msg
        return inner(name, args, agent_name)

    tools.run, tools._v029_flow = run, True
