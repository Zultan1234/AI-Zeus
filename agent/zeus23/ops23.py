"""V023: operations that make sense on the map and keep their promises.

* Areas with the right features: the story's places (docks, factory, airfield, church...) must exist in the area.
  The designer sees each town's real features; if the story needs docks and the area has none, the area is moved to
  the nearest town that has them. Story elements that are about a feature are placed ON it (feature centre), and
  "extract / return to HQ" objectives sit at HQ.
* Honest objectives: new kinds "meet" (talk to a named person: a player within 8 m of him, or a hold action on him)
  and "capture" (the named person surrenders, is captured or killed); "extract" without a hostage = players at HQ;
  "reach" needs the players to ARRIVE (they must have been outside it first - no instant completion on creation).
  A meet/capture objective whose person does not exist is reported to the brain at once.
* HQ knows the operation: its story, objectives and where, and the people HQ sent them to meet.
* An operation asked for in chat is planned like /op plan (events and twists included), then started.
"""
from __future__ import annotations

import json
import math
import re
import time

from zeus5.runtime import cprint
from zeus23.world23 import needed_features

MEET_RX = re.compile(r"\b(meet|contact|talk to|speak (to|with)|find|link up|rendezvous|receive|collect from|get .* from)\b", re.I)
CAPTURE_RX = re.compile(r"\b(capture|detain|arrest|apprehend|confront|seize|grab|nab|take .* alive|kill or capture)\b", re.I)
EXTRACT_RX = re.compile(r"\b(extract|exfil|return|back to|get out|rtb|withdraw)\b.*\b(hq|base|home|friendly lines)?\b", re.I)
HQ_RX = re.compile(r"\b(hq|base|home)\b", re.I)


def install(ctx, cfg, v):
    ctl = ctx.get("controller")
    if ctl is None:
        return
    from zeus18 import premise as P  # noqa: PLC0415
    P.KINDS.update({"meet", "capture"})
    P.PREMISE_SYS = P.PREMISE_SYS.replace(
        '"kind": "rescue|clear|reach|intel|extract|destroy"',
        '"kind": "rescue|clear|reach|intel|extract|destroy|meet|capture"').replace(
        "Rules: 2-4 objectives;",
        "Rules: 2-4 objectives; meet = talk to a named character (who must be in characters); capture = a named "
        "character must be detained (also in characters); every place the story needs (docks, factory, airfield, church...) "
        "must be a feature the chosen town really HAS (see TOWNS[].has);")
    P.REVISE_SYS = P.PREMISE_SYS + "\nYou get the previous idea and the admin's change request: return the full revised JSON."

    # ---- the towns offered to the premise carry their real features
    orig_disc = ctl._discovery_payload

    def discovery(contract):
        d = orig_disc(contract)
        mf = v.get("features")
        if mf is not None and mf.ready:
            for t in d.get("TOWNS") or []:
                t["has"] = mf.has(t["name"])
            d["MAP_FEATURE_RULE"] = ("A story place must be a feature the town really has (TOWNS[].has). Docks/harbour/port "
                                     "= only towns with 'docks'.")
        return d

    ctl._discovery_payload = discovery

    # ---- the premise's area must have what the story needs
    orig_prem = ctl._premise_call

    def premise_call(sys_prompt, payload, *a, **k):
        prem = orig_prem(sys_prompt, payload, *a, **k)
        if isinstance(prem, dict) and prem.get("area"):
            fixed = fix_area(ctx, v, prem, [t["name"] for t in payload.get("TOWNS") or []])
            if fixed:
                cprint("op", f"V023: {fixed}")
        return prem

    ctl._premise_call = premise_call

    # ---- the bound plan's elements go onto the real features; extraction goes home; objectives pair by meaning
    orig_graph = ctl._store_graph

    def store_graph(oid, plan, prem):
        try:
            notes = snap_to_features(ctx, v, plan, str(prem.get("area") or ""))
            if notes:
                cprint("op", "V023 placement: " + "; ".join(notes[:6]))
            prem = pair_objectives(plan, prem)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V023 placement: {e}")
        return orig_graph(oid, plan, prem)

    ctl._store_graph = store_graph

    # ---- honest objectives
    orig_preds = ctl._predicates

    def predicates(o, po, hostages, hq, pos):
        intent = str(o.get("intent") or o.get("name") or "")
        kind = o.get("kind")
        chars = _premise_chars(ctl)
        who = next((c for c in chars if c and c.lower() in intent.lower()), "")
        if kind == "meet" or (kind == "reach" and who and MEET_RX.search(intent)):
            return {"type": "met_character", "name": who or (chars[0] if chars else "")}, {}, []
        if kind == "capture" or (who and CAPTURE_RX.search(intent)):
            return {"type": "character_taken", "name": who or (chars[-1] if chars else "")}, {}, []
        if kind == "extract" and not hostages:
            return {"type": "players_near", "pos": list(hq[:2]) if hq else pos, "r": 150}, {}, []
        if kind == "reach" and EXTRACT_RX.search(intent) and HQ_RX.search(intent) and hq:
            return {"type": "players_near", "pos": list(hq[:2]), "r": 150}, {}, []
        return orig_preds(o, po, hostages, hq, pos)

    ctl._predicates = predicates
    outside: dict = {}
    orig_pred = ctl._pred

    def pred(p, op):
        t = (p or {}).get("type")
        if t == "met_character":
            return _met(ctx, ctl, p.get("name"))
        if t == "character_taken":
            return _taken(ctl, p.get("name"))
        if t == "players_near" and p.get("pos"):
            k = json.dumps([op.get("id"), p.get("pos"), p.get("r")])
            st = ctx.get("state")
            near = any(math.dist(pl["pos"][:2], p["pos"][:2]) <= float(p.get("r", 150)) for pl in st.players() if pl.get("pos")) if st else False
            if not near:
                outside[k] = True
                return False
            return bool(outside.get(k))                    # they must ARRIVE, not be standing there when it is created
        return orig_pred(p, op)

    ctl._pred = pred

    # ---- an operation asked for in chat: plan (with events) and run, like /op plan + /op start
    orig_req = ctl.request

    def request(text, who, channel="", source="chat", area="", premise=None, approved=False):
        if premise is None and source in ("chat", "consult") and (cfg.get("v023") or {}).get("chat_ops_use_planner", True):
            from zeus22 import app as app22  # noqa: PLC0415
            op = v.get("opfile")
            if op is not None and not v.get("planning"):
                v["planning"] = True
                op.data["briefing"] = f"{text.strip()} (asked by {who})"
                op.data["plan_file"] = ""
                op.data["name"] = f"Operation for {who} {time.strftime('%H%M')}"
                op.save()
                import threading  # noqa: PLC0415

                def work():
                    try:
                        from zeus22.planner import Planner  # noqa: PLC0415
                        from zeus22.opfile import Plan  # noqa: PLC0415
                        ok, msg = Planner(ctx, cfg, op, log=cprint).make()
                        cprint("op", msg)
                        if ok:
                            v["plan"] = Plan(op.plan_path())
                            prem = v["plan"].data.get("premise") or {}
                            ctl.out.say(f"Op idea - {prem.get('title')}: {prem.get('premise', '')[:220]} Say 'go' to start it.",
                                        "gm", "all")
                            v["awaiting_go"] = who
                        else:
                            ctl.out.say("I couldn't put that operation together - " + msg[:160], "gm", "all")
                    finally:
                        v["planning"] = False

                threading.Thread(target=work, daemon=True, name="v023-chatplan").start()
                return "planner", "Got it - planning an operation with its events. I'll show you the idea in a minute or two."
        return orig_req(text, who, channel, source, area, premise, approved)

    ctl.request = request
    orig_chat = ctl.handle_chat

    def handle_chat(who, text, channel):
        if v.get("awaiting_go") and P.APPROVE_RX.match(text or ""):
            v["awaiting_go"] = None
            from zeus22 import app as app22  # noqa: PLC0415
            r = app22.start_op(ctx)
            cprint("op", f"V023: {who} said go -> {r}")
            return "starting the operation"
        return orig_chat(who, text, channel)

    ctl.handle_chat = handle_chat


def _premise_chars(ctl) -> list:
    cur = ctl.store.current_op()
    prem = ((cur or {}).get("contract") or {}).get("premise") or {}
    return [str(c.get("name") or "") for c in prem.get("characters") or [] if c.get("name")]


def _char_key(ctx, name):
    reg = ctx.get("registry")
    if reg is None or not name:
        return ""
    for h in reg.lookup(name, 4):
        if h.get("_type") == "character" and h.get("key"):
            return h["key"]
    last = name.split()[-1]
    for h in reg.lookup(last, 4):
        if h.get("_type") == "character" and h.get("key"):
            return h["key"]
    return ""


def _met(ctx, ctl, name) -> bool:
    for ev in ctl._events("action_done"):
        if name and name.split()[-1].lower() in json.dumps(ev.get("data") or {}).lower():
            return True
    key = _char_key(ctx, name)
    if not key:
        return False
    ents = ctl._entities([key])
    st = ctx.get("state")
    for x in ents:
        if x.get("pos") and st is not None:
            if any(math.dist(pl["pos"][:2], x["pos"][:2]) <= 8 for pl in st.players() if pl.get("pos")):
                return True
    return False


def _taken(ctl, name) -> bool:
    last = str(name or "").split()[-1].lower() if name else ""
    for t in ("killed", "surrendered", "captured", "group_surrendered", "hostage_freed", "action_done"):
        for ev in ctl._events(t):
            blob = json.dumps(ev.get("data") or {}).lower()
            if last and last in blob and (t != "action_done" or any(w in blob for w in ("detain", "arrest", "cuff", "capture"))):
                return True
    return False


def fix_area(ctx, v, prem, towns) -> str:
    mf = v.get("features")
    if mf is None or not mf.ready:
        return ""
    text = " ".join([str(prem.get(k) or "") for k in ("title", "premise", "player_goal")] +
                    [str(o.get("intent") or "") for o in prem.get("objectives") or []] +
                    [str(c.get("where_hint") or "") for c in prem.get("characters") or []])
    need = needed_features(text)
    if not need:
        return ""
    has = set(mf.has(prem["area"]))
    missing = [k for k in need if k not in has]
    if not missing:
        prem["_features"] = {k: mf.where(k, prem["area"]) for k in need}
        return ""
    hq = None
    try:
        hq = ctx["state"].resolve("HQ")
    except Exception:                                      # noqa: BLE001
        pass
    best = None
    for t in towns or [p["name"] for p in mf.places]:
        th = set(mf.has(t))
        score = sum(k in th for k in need)
        if score == 0:
            continue
        pt = (mf.get(t) or {}).get("pos")
        d = math.dist(hq[:2], pt[:2]) if hq and pt else 0
        if best is None or (score, -d) > (best[0], -best[1]):
            best = (score, d, t)
    if best is None:
        return f"the story needs {', '.join(missing)} but no nearby town has it - kept {prem['area']}"
    old = prem["area"]
    prem["area"] = best[2]
    prem["_features"] = {k: mf.where(k, best[2]) for k in need}
    return f"the story needs {', '.join(need)}; {old} has none of {', '.join(missing)} - the operation moves to {best[2]}"


def snap_to_features(ctx, v, plan, area) -> list:
    mf = v.get("features")
    notes = []
    hq = None
    try:
        hq = ctx["state"].resolve("HQ")
    except Exception:                                      # noqa: BLE001
        pass
    used: dict = {}
    for ph in plan.get("phases") or []:
        for e in ph.get("elements") or []:
            if not isinstance(e, dict) or not e.get("pos"):
                continue
            words = " ".join(str(e.get(k) or "") for k in ("name", "description", "set", "template", "kind", "composition",
                                                           "informant_name", "story"))
            if e.get("type") == "objective" and EXTRACT_RX.search(words) and HQ_RX.search(words) and hq:
                if math.dist(e["pos"][:2], hq[:2]) > 200:
                    e["pos"] = [round(hq[0]), round(hq[1])]
                    notes.append(f"{e.get('name') or 'extract'} -> HQ")
                continue
            if mf is None or not mf.ready or not area:
                continue
            for kind in needed_features(words):
                c = mf.where(kind, area)
                if c and math.dist(e["pos"][:2], c) > 120:
                    n = used.get(kind, 0)
                    used[kind] = n + 1
                    ang = math.radians(n * 72)
                    off = 0 if n == 0 else 30
                    e["pos"] = [round(c[0] + off * math.sin(ang)), round(c[1] + off * math.cos(ang))]
                    notes.append(f"{e.get('type')} '{(e.get('name') or e.get('description') or '')[:30]}' -> {kind} of {area}")
                    break
    return notes


def _words(t) -> set:
    return {w for w in re.findall(r"[a-z]{4,}", str(t).lower())}


def pair_objectives(plan, prem) -> dict:
    """V018 paired premise objective i with the i-th objective element of the plan; when the designer ordered them
    differently, 'Meet Nikos' was reported as 'Confront Vlachos: done'. Pair them by shared words instead."""
    plan_objs = [e for ph in plan.get("phases") or [] for e in ph.get("elements") or [] if e.get("type") == "objective"]
    objs = list(prem.get("objectives") or [])
    if len(plan_objs) < 2 or len(objs) < 2:
        return prem
    left = list(range(len(objs)))
    order = []
    for po in plan_objs:
        pw = _words(" ".join(str(po.get(k) or "") for k in ("name", "description")))
        if not left:
            break
        best = max(left, key=lambda i: len(pw & _words(objs[i].get("intent"))))
        order.append(best)
        left.remove(best)
    order += left
    if order == list(range(len(objs))):
        return prem
    prem = dict(prem)
    prem["objectives"] = [objs[i] for i in order]
    return prem


def hq_facts(ctx, ctl) -> list:
    """What HQ knows about the live operation: its story, objectives with places, the people it sent them to."""
    cur = ctl.store.current_op() if ctl is not None else None
    if not cur:
        return []
    prem = (cur.get("contract") or {}).get("premise") or {}
    out = [f"Operation {prem.get('title') or cur.get('name') or ''}: {prem.get('premise') or ''}".strip()]
    if prem.get("player_goal"):
        out.append(f"Goal: {prem['player_goal']}")
    for o in ctl.store.objectives(cur["id"]):
        site = o.get("site") or {}
        out.append(f"Objective {o['id']} {o['name']} ({o['status']}): {site.get('desc') or ''} at {site.get('pos')}")
    for c in prem.get("characters") or []:
        out.append(f"Contact: {c.get('name')} ({c.get('role')}) {c.get('where_hint') or ''}")
    return out
