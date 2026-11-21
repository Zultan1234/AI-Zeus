"""V026 HONEST TASKS - a task is done when the thing it says has happened, not when someone stands near a spot.

The V025 playtest (2026-11-20):
* "Meet Kostas" was marked done although nobody found Kostas: mahdi was TELEPORTED onto the meeting spot and the task
  was a plain "reach". (The V023 meet check never matched: it looked for "Kostas Vlachos" in "Meet Kostas at the docks".)
  Now a meet task needs a real talk: a player speaks to him (direct chat) or uses "Talk to <name>" on him. When the task
  becomes current he gets that action, stops wandering, and the task marker sits on HIM.
* "Recover the grey case from the fish warehouse: done" fired when the van's notebook was taken - 2 km away. Two bugs:
  tasks still waiting for an earlier one were checked anyway, and "intel" meant ANY intel. Now only the current task(s)
  are checked, and an intel/search task needs intel or a search near ITS place.
* "Bring the grey case back to HQ" was done when a player RESPAWNED at HQ. Arrivals now count only for players who
  travelled there (a jump of 300 m+ - respawn, teleport - doesn't count for 2 minutes), and a task at HQ needs every
  other main task done first.
* The game's own task zones flip to "captured" when someone walks in; the brain was told "objective captured" and said
  "case is home". That event now says what it really means.
"""
from __future__ import annotations

import json
import math
import re
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

SEARCH_RX = re.compile(r"\b(search|recover|retrieve|find|grab|collect|get|secure|take|steal|pick up|loot|check)\b", re.I)
MEET_RX = re.compile(r"\b(meet|contact|talk to|speak (to|with)|link up|rendezvous|question|interview|ask)\b", re.I)
HQ_RX = re.compile(r"\b(hq|base|home)\b", re.I)
DONE = ("done",)


def name_tokens(name: str) -> list:
    return [t for t in re.findall(r"[A-Za-z]+", str(name or "")) if len(t) >= 4]


def who_in(intent: str, chars: list) -> str:
    """The premise character the task names (any name part of 4+ letters: 'Kostas' finds 'Kostas Vlachos')."""
    low = str(intent or "").lower()
    for c in chars:
        if c and any(re.search(r"\b" + re.escape(t.lower()) + r"\b", low) for t in name_tokens(c)):
            return c
    return ""


class Jumps:
    """Players who jumped (respawn / teleport): their arrivals don't count for a while."""

    def __init__(self, hold_s=120, jump_m=300):
        self.last: dict = {}
        self.jumped: dict = {}
        self.hold_s, self.jump_m = hold_s, jump_m

    def update(self, players, now=None):
        now = now or time.time()
        for p in players:
            nm, pos = p.get("name"), p.get("pos")
            if not nm or not pos:
                continue
            prev = self.last.get(nm)
            if prev is not None:
                dt = max(0.5, now - prev[0])
                if math.dist(prev[1], pos[:2]) > self.jump_m and math.dist(prev[1], pos[:2]) / dt > 60:   # >216 km/h = a jump
                    self.jumped[nm] = now
            self.last[nm] = (now, list(pos[:2]))

    def ok(self, name, now=None) -> bool:
        now = now or time.time()
        return now - self.jumped.get(name, -1e9) > self.hold_s


def install(ctx, cfg, v26):
    ctl = ctx.get("controller")
    if ctl is None:
        return
    jumps = Jumps()
    v26["jumps"] = jumps
    from zeus23 import ops23  # noqa: PLC0415

    # ------------------------------------------------------------------ which check a task gets
    orig_preds = ctl._predicates

    def predicates(o, po, hostages, hq, pos):
        intent = str(o.get("intent") or o.get("name") or "")
        kind = o.get("kind")
        chars = ops23._premise_chars(ctl)
        who = who_in(intent, chars)
        if who and (kind == "meet" or (kind == "reach" and MEET_RX.search(intent))):
            return {"type": "talked_to", "name": who}, {"type": "character_dead", "name": who}, []
        if pos and (kind == "intel" or (kind == "reach" and SEARCH_RX.search(intent) and not (hq and math.dist(pos[:2], hq[:2]) < 300))):
            return {"type": "search_near", "pos": list(pos[:2]), "r": 250, "words": intent}, {}, []
        return orig_preds(o, po, hostages, hq, pos)

    ctl._predicates = predicates
    orig_pred = ctl._pred
    outside: dict = {}

    def pred(p, op):
        t = (p or {}).get("type")
        if t == "talked_to":
            return talked(ctx, ctl, p.get("name"))
        if t == "character_dead":
            return char_dead(ctx, p.get("name"))
        if t == "search_near":
            return searched_near(ctx, ctl, op, p)
        if t == "players_near" and p.get("pos"):
            return arrived(ctx, ctl, op, p, outside, jumps)
        return orig_pred(p, op)

    ctl._pred = pred

    # ------------------------------------------------------------------ only the current tasks are checked
    def evaluate_objectives(op):
        evaluate(ctl, op)

    ctl.evaluate_objectives = evaluate_objectives
    _event_words(ctx, ctl)


def evaluate(ctl, op):
    oid = op["id"]
    objs = ctl.store.objectives(oid)
    done = {o["id"] for o in objs if o["status"] == "done"}
    hq = ctl._hq()
    for o in objs:
        if o["status"] in ("done", "failed"):
            continue
        if o["status"] == "pending" and all(p in done for p in o["prereq"]):
            ctl.store.set_objective(oid, o["id"], "active")
            o["status"] = "active"
        if o["status"] != "active":
            continue                                          # V026: a task still waiting for an earlier one is not checked
        pos = (o.get("site") or {}).get("pos")
        if hq and pos and math.dist(pos[:2], hq[:2]) < 300:
            others = [x for x in objs if x["id"] != o["id"] and not x["optional"] and x["status"] != "done"
                      and not ((x.get("site") or {}).get("pos") and math.dist(x["site"]["pos"][:2], hq[:2]) < 300)]
            if others:
                continue                                      # V026: home only after the rest
        if ctl._pred(o["success"], op):
            ctl.store.set_objective(oid, o["id"], "done")
            done.add(o["id"])
            ctl.store.add_fact(oid, o["id"], "status", "done", "observed", json.dumps(o["success"])[:120])
            ctl.out.say(f"Good work - {o['name']}: done.", "hq", "all", operation_id=oid, assertions=[f"objective_done:{o['id']}"])
        elif o["failure"] and ctl._pred(o["failure"], op):
            if o["fallbacks"] and not (o["info"] or {}).get("fallback_used"):
                ctl._activate_fallback(op, o)
            else:
                ctl.store.set_objective(oid, o["id"], "failed")
                ctl.out.say(f"Bad news - {o['name']} can't be completed any more.", "hq", "all", operation_id=oid)
    objs = ctl.store.objectives(oid)
    main = [o for o in objs if not o["optional"]]
    if main and all(o["status"] in ("done", "failed") for o in main):
        ctl._debrief(op, "success" if all(o["status"] == "done" for o in main) else "failure")
    for ev in ctl._events("killed"):
        name = str(ev["data"].get("name") or "")
        for o in objs:
            if o["fallbacks"] and o["status"] in ("pending", "active") and not (o["info"] or {}).get("fallback_used"):
                if any(name and name.lower() in str(e["spec"].get("informant_name", "")).lower() for e in ctl.store.elements(oid)):
                    ctl._activate_fallback(op, o)


# ---------------------------------------------------------------------- checks
def char_key(ctx, name) -> str:
    reg = ctx.get("registry")
    if reg is None or not name:
        return ""
    for t in [name] + name_tokens(name)[::-1]:
        for h in reg.lookup(t, 6) or []:
            if h.get("_type") == "character" and h.get("key") and any(x.lower() in str(h.get("name") or "").lower() for x in name_tokens(name)):
                return h["key"]
    return ""


def talked(ctx, ctl, name) -> bool:
    toks = [t.lower() for t in name_tokens(name)]
    for ev in ctl._events("action_done"):
        d = ev.get("data") or {}
        blob = json.dumps(d).lower()
        if toks and any(t in blob for t in toks) and ("talk" in blob or "meet" in blob or "speak" in blob):
            return True
    reg = ctx.get("registry")
    key = char_key(ctx, name)
    if reg is not None and key:
        try:
            with reg._lock:
                r = reg.con.execute("SELECT met FROM characters WHERE key=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
            return bool(r and r[0])
        except Exception:                                  # noqa: BLE001
            return False
    return False


def char_dead(ctx, name) -> bool:
    reg = ctx.get("registry")
    key = char_key(ctx, name)
    if reg is None or not key:
        return False
    e = reg.entity(key) or {}
    return str(e.get("state") or "") in ("dead", "destroyed")


def _ent_pos(reg, key):
    for k in (key, str(key).split("-")[0]):
        e = reg.entity(k) if reg is not None and k else None
        if e and e.get("x") is not None:
            return [e["x"], e["y"]]
    return None


def searched_near(ctx, ctl, op, p) -> bool:
    reg = ctx.get("registry")
    pos, r = p["pos"], float(p.get("r", 250))
    words = {w for w in re.findall(r"[a-z]{5,}", str(p.get("words") or "").lower())}
    for t in ("intel_found", "action_done"):
        for ev in ctl._events(t):
            d = ev.get("data") or {}
            ep = _ent_pos(reg, d.get("key")) if d.get("key") else None
            if ep and math.dist(ep, pos) <= r:
                return True
            if ep is None and t == "intel_found":
                blob = set(re.findall(r"[a-z]{5,}", (str(d.get("title")) + " " + str(d.get("text"))).lower()))
                if len(words & blob) >= 2:
                    return True
    # nothing to search there at all (nothing was placed): arriving is the task
    if reg is not None:
        try:
            near = reg.near(pos, r, ["intel", "documents", "laptop"])
        except Exception:                                  # noqa: BLE001
            near = []
        if not near:
            return arrived(ctx, ctl, op, {"pos": pos, "r": min(r, 150)}, {}, None, need_outside=False)
    return False


def arrived(ctx, ctl, op, p, outside, jumps, need_outside=True) -> bool:
    st = ctx.get("state")
    if st is None:
        return False
    pls = [pl for pl in st.players() if pl.get("pos")]
    if jumps is not None:
        jumps.update(pls)
    near = [pl for pl in pls if math.dist(pl["pos"][:2], p["pos"][:2]) <= float(p.get("r", 150))
            and (jumps is None or jumps.ok(pl.get("name")))]
    k = json.dumps([op.get("id"), p.get("pos"), p.get("r")])
    if not near:
        outside[k] = True
        return False
    return bool(outside.get(k)) or not need_outside


# ---------------------------------------------------------------------- the game's task zones
def _event_words(ctx, ctl):
    """'objective X: enemy -> captured' from the game only means someone walked into its zone."""
    d = ctx.get("director")
    if d is None or getattr(d, "_v026_words", False):
        return
    orig = d.push_internal

    def push_internal(text, *a, **k):
        t = str(text)
        m = re.match(r"EVENT: objective (.+?): \w+ -> captured", t)
        if m:
            cur = ctl.store.current_op()
            name = m.group(1).strip().lower()
            for o in ctl.store.objectives(cur["id"]) if cur else []:
                if o["status"] != "done" and (o["name"].lower()[:24] in name or name[:24] in o["name"].lower()):
                    t = (f"EVENT: a player walked into the game zone of '{m.group(1)}'. That is NOT the task done - the operation "
                         f"says '{o['name']}' is still {o['status']} ({_needs(o)}). Don't say it is done; react only if it helps.")
                    break
            else:
                if cur:
                    t += " (only means a player is in that zone - check operation_status before saying a task is done)"
        return orig(t, *a, **k)

    d.push_internal = push_internal
    d._v026_words = True


def _needs(o) -> str:
    t = (o.get("success") or {}).get("type")
    return {"talked_to": f"a player must TALK to {(o['success'] or {}).get('name')}",
            "search_near": "they must search / take what is there",
            "players_near": "players must get there themselves",
            "hostage_rescued": "the hostage must be freed and brought out"}.get(t, "its condition is not met yet")


# ---------------------------------------------------------------------- the person to meet: action + marker on him
def meet_upkeep(ctx, ctl, state: dict):
    cur = ctl.store.current_op()
    if not cur or cur.get("state") != "ACTIVE":
        return
    tools = ctx["tools"]
    reg = ctx.get("registry")
    for o in ctl.store.objectives(cur["id"]):
        s = o.get("success") or {}
        if o["status"] != "active" or s.get("type") != "talked_to":
            continue
        name = s.get("name")
        key = char_key(ctx, name)
        if not key:
            continue
        k = (cur["id"], o["id"])
        if k not in state:
            first = name_tokens(name)[0] if name_tokens(name) else name
            r = tools._q(f"[{sqv(key)}, {sqv('Talk to ' + first)}] call AIZ26_fnc_talkAction", timeout=6)
            state[k] = time.time()
            cprint("op", f"V026: {o['id']} needs a talk - 'Talk to {first}' is on {key} ({'ok' if isinstance(r, dict) and r.get('ok') else r})")
        pos = _ent_pos(reg, key)
        site = o.get("site") or {}
        if pos and (not site.get("pos") or math.dist(pos, site["pos"][:2]) > 25):
            site = dict(site, pos=[round(pos[0]), round(pos[1])])
            ctl.store._x("UPDATE objectives SET site=? WHERE operation_id=? AND id=?", (json.dumps(site), cur["id"], o["id"]))
