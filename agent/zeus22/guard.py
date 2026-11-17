"""V022: what is wrapped around V020's tools.

install(ctx, cfg, v22) after V020's build():
  * the speech guard on gm_say / radio: Zeus never says he is asking command / checking with Zeus / forwarding;
    HQ's radio lines about the enemy must be in HQ's knowledge (zeus22/hq.py);
  * every delivered Zeus/HQ line is kept in the player's memory, and summaries are refreshed in the background;
  * the new tools: update_briefing, release_intel, event_done, fire_event, op_plan, remember_player.
patch_bridge(Bridge) -> a Bridge class that re-sends a command file the mission's counter skipped.
"""
from __future__ import annotations

import json
import re
import threading
import time
import types

from zeus5.runtime import cprint

ASKING = re.compile(r"\b(ask(ing|ed)?|check(ing)? with|consult(ing)?|forward(ing|ed)?|relay(ing)?|pass(ing)? (it|this|that) "
                    r"(up|on)|run(ning)? (it|this) (by|past)|wait(ing)? for (approval|word|the go)|need(s)? (approval|clearance) from|"
                    r"get(ting)? back to you after)\b[^.!?]{0,30}\b(command|hq|zeus|the director|higher|upstairs|the boss|the gm|approval)\b",
                    re.I)
ASKING_REFUSAL = ("REFUSED: you are Zeus, the one brain of this game - nobody is above you. Never say you are asking "
                  "command, checking with Zeus or forwarding anything. Decide and act now; if it takes a moment, say "
                  "\"Working on it, give me a moment.\"")
EXEMPT = ("pilot", "twists", "operator", "comms18", "brain:ack", "designer", "controller")

T22 = {
    "update_briefing": {"description": "The operation really changed (a twist, a new objective, the players took another "
                                       "route): write the new short briefing into operation.json (the owner sees it) and "
                                       "say why.",
                        "input_schema": {"type": "object", "properties": {"briefing": {"type": "string"},
                                                                           "why": {"type": "string"}},
                                         "required": ["briefing", "why"]}},
    "release_intel": {"description": "HQ learns a fact from a source (budgeted, a few an hour): after this HQ may say it on "
                                     "the radio, naming the source. Only facts a source would really have; vague is "
                                     "better than exact.",
                      "input_schema": {"type": "object", "properties": {"fact": {"type": "string"},
                                                                         "source": {"type": "string"}},
                                       "required": ["fact", "source"]}},
    "event_done": {"description": "Report a planned event: done (what you built) or not now (done=false, why; it is "
                                  "tried again later).",
                   "input_schema": {"type": "object", "properties": {"id": {"type": "string"}, "result": {"type": "string"},
                                                                      "done": {"type": "boolean"}},
                                    "required": ["id", "result"]}},
    "fire_event": {"description": "Bring a planned event forward now (e.g. a manual one, or one that fits this moment).",
                   "input_schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    "op_plan": {"description": "The operation plan: story, objectives, planned events and their state, what HQ knows.",
                "input_schema": {"type": "object", "properties": {}}},
    "remember_player": {"description": "Keep a short fact about a player for later sessions (what they like, a promise, "
                                       "a running joke).",
                        "input_schema": {"type": "object", "properties": {"player": {"type": "string"},
                                                                           "fact": {"type": "string"}},
                                         "required": ["player", "fact"]}},
}


def install(ctx, cfg, v22: dict):
    import zeus_v020 as z  # noqa: PLC0415
    z.T.update(T22)
    z.META |= {"update_briefing", "release_intel", "event_done", "fire_event", "op_plan", "remember_player"}
    tools = ctx["tools"]
    orig_run = tools.run
    ctx["last_speech"] = {"t": 0.0}

    def run(name, args, agent_name="director"):
        args = dict(args or {})
        if name in ("gm_say", "radio") and isinstance(args.get("message"), str) and not str(agent_name).startswith(EXEMPT):
            if ASKING.search(args["message"]):
                cprint("warn", f"speech guard: '{args['message'][:80]}' -> refused (asking command)")
                return ASKING_REFUSAL
            hq = v22.get("hq")
            if name == "radio" and hq is not None:
                why = hq.check(args["message"])
                if why:
                    cprint("warn", f"HQ knowledge: '{args['message'][:80]}' -> refused")
                    return why
        out = orig_run(name, args, agent_name)
        ok = not str(out).startswith(("REFUSED", "INVALID", "FAILED", "tool error", "NOT", "UNKNOWN", "NO_"))
        if ok and name in ("gm_say", "radio"):
            ctx["last_speech"] = {"t": time.time(), "who": args.get("player") or ""}
            _remember_reply(ctx, v22, name, args)
        return out

    tools.run = run

    def add(fname, fn):
        setattr(tools, "t_" + fname, types.MethodType(fn, tools))

    def t_update_briefing(self, a, who):
        op = v22.get("opfile")
        return op.update_briefing(a["briefing"], a.get("why", "")) if op is not None else "NOT_AVAILABLE: no operation file"

    def t_release_intel(self, a, who):
        hq = v22.get("hq")
        return hq.release(a["fact"], a["source"]) if hq is not None else "NOT_AVAILABLE"

    def t_event_done(self, a, who):
        r = v22.get("events")
        if r is None:
            return "NOT_AVAILABLE: no plan running"
        out = r.mark(a["id"], a.get("result", ""), bool(a.get("done", True)))
        try:
            r.plan.save()
        except Exception:                                  # noqa: BLE001
            pass
        return out

    def t_fire_event(self, a, who):
        r = v22.get("events")
        if r is None or not r.running:
            return "NOT_AVAILABLE: no plan running"
        e = next((e for e in r.plan.events if str(e.get("id")) == str(a["id"])), None)
        if e is None:
            return f"NOT_FOUND: {a['id']}"
        r.fire(e, by=f"brought forward by {who}")
        return f"event {a['id']} queued: you will get it as PLANNED EVENT in a moment"

    def t_op_plan(self, a, who):
        r, op = v22.get("events"), v22.get("opfile")
        plan = (r.plan.data if r is not None else (v22.get("plan").data if v22.get("plan") is not None else {}))
        if not plan:
            return "no plan loaded (/plan makes one from operation.json)"
        p = plan.get("premise") or {}
        ev = [{k: e.get(k) for k in ("id", "kind", "when", "what", "done", "result")} for e in plan.get("events") or []]
        return json.dumps({"title": p.get("title"), "area": p.get("area"), "goal": p.get("player_goal"),
                           "objectives": p.get("objectives"), "events": ev,
                           "briefing_now": op.briefing if op is not None else ""}, ensure_ascii=False)[:3500]

    def t_remember_player(self, a, who):
        mem = v22.get("players")
        if mem is None:
            return "NOT_AVAILABLE"
        mem.add_fact(a["player"], a["fact"])
        return f"remembered about {a['player']}: {a['fact'][:80]}"

    for n, f in (("update_briefing", t_update_briefing), ("release_intel", t_release_intel), ("event_done", t_event_done),
                 ("fire_event", t_fire_event), ("op_plan", t_op_plan), ("remember_player", t_remember_player)):
        add(n, f)


RECALL_SYS = """You keep the game master's memory of ONE player in an Arma 3 co-op group. You get the old summary, the
old facts and the new chat lines between this player and the game master (ZEUS) or headquarters (HQ).
Write an updated summary of at most 100 words: who the player is to the game master (tone, what they like to do, what
they asked for, what was promised or refused, running jokes, unfinished requests). Keep what still matters. Then list
up to 8 short facts worth remembering (each under 15 words). Only use what is in the lines. Do not invent.
Reply with ONE JSON object: {"summary": "...", "facts": ["...", "..."]}"""


def _remember_reply(ctx, v22, name, args):
    mem = v22.get("players")
    if mem is None:
        return
    who = args.get("player") or (ctx.get("replying") or {}).get("who") or ""
    if not who:
        return
    try:
        mem.reply(who, "hq" if name == "radio" else "zeus", args.get("message", ""))
        if mem.needs_summary(who):
            threading.Thread(target=_summarise, args=(ctx, mem, who), daemon=True).start()
    except Exception as e:                                 # noqa: BLE001
        cprint("warn", f"player memory: {e}")


def _summarise(ctx, mem, who):
    try:
        inp = mem.summary_input(who)
        p, _u = ctx["client"].json_call("role:designer", RECALL_SYS, inp, 600, temperature=0.3)
        if isinstance(p, dict) and p.get("summary"):
            mem.set_summary(who, str(p["summary"])[:900], [str(f)[:120] for f in p.get("facts") or []][:8],
                            upto=inp.get("upto"))
            cprint("chat", f"player memory: summary of {who} updated")
    except Exception as e:                                 # noqa: BLE001
        cprint("warn", f"player memory summary: {e}")


def patch_bridge(Bridge):
    """V021's lesson: the mission's counter sometimes moves past a command file without running it (no BEGIN, no GAP).
    The heartbeat shows it; the file is sent again under a new number."""

    class Bridge22(Bridge):
        def send(self, code, label="", spawn=False):
            n = super().send(code, label, spawn)
            with self._lock:
                b = self.batches.get(n)
                if b is not None:
                    b["sent_t"] = time.time()
            return n

        def query(self, expr, timeout=None, spawn=False):
            """V023: the reply wraps the expression in ( ); several statements there are a script error (the V022
            playtest's 'Error Missing )' from the NPC-claims check). Statements are run inside call { }."""
            e = str(expr).strip()
            if ";" in e and not e.startswith("call {"):
                e = "call {" + e + "}"
            return super().query(e, timeout=timeout, spawn=spawn)

        def on_marker(self, kind, n):
            if kind == "BEGIN":
                with self._lock:
                    b = self.batches.get(n)
                    if b is not None:
                        b["began"] = True
            super().on_marker(kind, n)

        def resync(self, engine_expects, mode=None):
            super().resync(engine_expects, mode)
            now = time.time()
            with self._lock:
                skipped = [n for n, b in self.batches.items()
                           if n < engine_expects and not b.get("end") and not b.get("began")
                           and n in self.bodies and n not in self.resent and now - float(b.get("sent_t") or now) > 3]
            for n in skipped:
                m = self.resend(n)
                if m is not None:
                    cprint("warn", f"bridge: the mission skipped command {n}; sent again as {m}")

    return Bridge22
