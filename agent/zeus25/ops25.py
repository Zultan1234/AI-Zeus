"""V025 fixes from the V024 playtest logs (both players' chat, the console log and the .rpt).

Starting an operation
* "go" was thrown away as an Arma radio callout (11 times: "chat ignored (callout): mahdi: go") - the op sat in
  AWAITING_ADMIN for 9 minutes. Plain go / GO / goooo / "@zeus go" are chat now.
* Nobody in the game counted as an admin (config admins was empty and the host check failed), so even a real "go" would
  not have approved it. With no admins configured, every player in the game may approve (v025.anyone_can_approve).
* "Zeus can you start building the op?" drafted a THIRD operation instead of approving the waiting one. While an operation
  waits for a go, "start / build / launch the op" and "go" approve it; no new plan is drafted while one is live.
* "the story needs warehouse and there is none near the area" failed the whole operation twice. A missing landmark is
  now dressed from an ordinary building (noted for the build) - never a failure.
* The area moved to "factory" (a map label, not a town): the briefing said "between HQ and factory". Only real towns can
  be chosen, and a place a player named in chat in the last 10 min is kept even if it is close to HQ.

Close quarters (CQB)
* Every operation has one building to clear room by room: the designer is asked for it, and if the plan has none the
  biggest stronghold is made one (6+ men), or one is added at the last clear objective. garrison_building with 5+ men (or
  cqb=true) picks the building with the most rooms nearby and spreads the men over every floor (AIZ25_fnc_cqbFill).

Small fixes
* 'objective:O3', 'vehicle:M1083A1P2', 'npc:...' are understood as locations.
* replace_vehicle keeps the vehicle's job (an ammo truck stays an ammo truck) and does not move it afterwards unless a
  player asked ("the tank WAS fine why did u move it").
* give_kit: put a unit class's loadout on a player, or a box with exactly that kit ("I want USAF SOCOM kits").
* HQ learns what the players did (objectives done, intel taken, hostages freed) - V024 refused "case is ours".
* /note <text> in the console (and "note:" / "feedback:" in game chat) is saved to logs/notes_<date>.md.
"""
from __future__ import annotations

import json
import math
import queue
import re
import threading
import time
import types
from pathlib import Path

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus25 import travel25

TOWN_TYPES = {"NameVillage", "NameCity", "NameCityCapital"}
GO_RX = re.compile(r"^(go+|go go go|gogo+|let'?s go+|send it|do it)\s*[!.]*$", re.I)
START_RX = re.compile(r"\b(start|build|begin|launch|run|kick off|set up|start building)\b.{0,30}\b(op|operation|mission|it)\b", re.I)
ZEUS_PREFIX = re.compile(r"^\s*@?zeus\W*", re.I)
NOTE_CHAT_RX = re.compile(r"^\s*(note|feedback|bug)\s*[:\-]\s*(.+)$|\bfor feedback\b", re.I)
MOVE_RX = re.compile(r"\b(move|park|put|place|under|shed|spot|back|there|here|closer|away|beside|next to)\b", re.I)
ROLE_WORDS = {"ammo": r"\b(ammo|ammunition|rearm)\b", "fuel": r"\b(fuel|tanker|refuel)\b", "repair": r"\b(repair)\b",
              "medical": r"\b(medical|ambulance|medevac|medic)\b"}

DESIGNER_V25 = """
V025 CLOSE QUARTERS: every operation has ONE building to clear room by room - a "stronghold" element with "cqb": true,
"count": 6-8, "building": "any" (the build picks the building with the most rooms near the location), and an
objective of kind "clear" at the same location named "Clear the <building>". Put it where the story's main fight is.
Other defenders stay outside it (sentries, a patrol). Hostages and intel go inside or next to it."""

GIVE_KIT = {"description": "Put a ready kit on a player: the full loadout of a unit class (e.g. 'USAF SOCOM operator', "
                           "'RHS SOCOM rifleman', 'marksman', or a class name). to='player' dresses him now; to='box' puts a box "
                           "at his feet with exactly that kit. Use it when a player asks for a loadout - never say the engine "
                           "can't.",
            "input_schema": {"type": "object", "properties": {"player": {"type": "string"}, "kit": {"type": "string"},
                                                              "to": {"type": "string", "enum": ["player", "box"]}},
                             "required": ["player", "kit"]}}


def install(ctx, cfg, v):
    import zeus_v020 as z  # noqa: PLC0415
    c25 = cfg.get("v025") or {}
    v25 = ctx.setdefault("v025", {"chat": [], "replaced": {}, "notes_path": None})
    _chat_fixes(z)
    _notes(z, ctx)
    ctl = ctx.get("controller")
    if ctl is not None:
        _approval(ctx, cfg, c25, v, v25, ctl)
        _no_fail_landmarks(ctl)
    _area(ctx, v, v25)
    _cqb_design(ctx)
    _plans(c25)
    _tools(ctx, cfg, v25)


# ====================================================================== chat
def _chat_fixes(z):
    orig = z.is_callout

    def is_callout(text):
        t = ZEUS_PREFIX.sub("", str(text or "")).strip()
        if GO_RX.match(t) or re.fullmatch(r"(stop|wait|hold on)\s*[!.]*", t, re.I):
            return False                                   # V025: a person typed it (Arma's radio says "Move", "Regroup")
        return orig(text)

    z.is_callout = is_callout


def note_path(ctx) -> Path:
    import zeus_v020 as z  # noqa: PLC0415
    d = Path(z.ROOT) / "logs"
    d.mkdir(exist_ok=True)
    return d / f"notes_{time.strftime('%Y%m%d')}.md"


def save_note(ctx, who, text) -> str:
    p = note_path(ctx)
    ctl = ctx.get("controller")
    cur = ctl.store.current_op() if ctl is not None else None
    line = f"- {time.strftime('%H:%M:%S')} **{who}**: {str(text).strip()}" + (f"  _(op {cur['name']}: {cur['state']})_" if cur else "") + "\n"
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(line)
    return str(p)


def _notes(z, ctx):
    """/note <text> in the console is saved to logs/notes_<date>.md (V024 had no /note: typed notes were lost)."""

    class NoteQueue(queue.Queue):
        def put(self, item, block=True, timeout=None):
            if isinstance(item, str) and re.match(r"^/notes?\b", item.strip(), re.I):
                s = item.strip()
                if re.match(r"^/notes\s*$", s, re.I):
                    p = note_path(ctx)
                    cprint("system", "NOTES (" + p.name + "):\n" + (p.read_text(encoding="utf-8")[-3000:] if p.exists() else "none yet"))
                    return None
                body = re.sub(r"^/note\s*", "", s, flags=re.I)
                if body:
                    cprint("system", f"note saved -> {save_note(ctx, 'operator', body)}")
                else:
                    cprint("system", "/note <text> saves a note to logs/notes_<date>.md; /notes shows them")
                return None
            return super().put(item, block, timeout)

    z.queue = types.SimpleNamespace(Queue=NoteQueue, Empty=queue.Empty)
    z.HELP = str(getattr(z, "HELP", "")) + "\n  /note <text>   save a note for the developer (logs/notes_<date>.md); /notes lists them"


# ====================================================================== approving and starting
def _approval(ctx, cfg, c25, v, v25, ctl):
    from zeus18 import premise as P  # noqa: PLC0415
    anyone = bool(c25.get("anyone_can_approve", True))
    orig_admin = ctl.is_admin

    def is_admin(who):
        if orig_admin(who):
            return True
        if not anyone or (cfg.get("admins") or []) or (ctl.c.get("admins") or []):
            return False
        try:
            names = {str(p.get("name") or "").lower() for p in ctx["state"].players()}
        except Exception:                                  # noqa: BLE001
            names = set()
        return bool(who) and str(who).lower() in names

    ctl.is_admin = is_admin
    orig_chat = ctl.handle_chat

    def handle_chat(who, text, channel):
        t = str(text or "").strip()
        now = time.time()
        v25["chat"] = [x for x in v25["chat"] if now - x[0] < 600][-30:] + [(now, who, t)]
        if NOTE_CHAT_RX.search(t):
            try:
                save_note(ctx, who, t)
                cprint("system", f"V025: {who}'s feedback saved to logs/{note_path(ctx).name}")
            except OSError:
                pass
        bare = ZEUS_PREFIX.sub("", t).strip()
        cur = ctl.store.current_op()
        go_like = bool(P.APPROVE_RX.match(bare) or GO_RX.match(bare) or START_RX.search(bare)
                       or (len(bare) < 40 and re.search(r"\bgo+\s*[!.]*\s*$", bare, re.I)))
        if cur and go_like and is_admin(who):
            if cur["state"] == "AWAITING_ADMIN":
                cprint("op", f"V025: {who} said go -> approving {cur['id']}")
                return ctl.approve(cur["id"], who)
            if cur["state"] == "READY":
                return ctl.launch(cur["id"], who)
        if cur and cur["state"] not in ("FAILED", "CANCELLED", "DONE", "ENDED", "DEBRIEF", "CLOSED") and P.is_op_request(t) \
                and not re.search(r"\b(new|another|different|second)\b", t, re.I):
            line = ctl.status_line()
            ctl.out.say(line, "zeus", who)
            return line                                   # V025: no new plan while one is live
        return orig_chat(who, text, channel)

    ctl.handle_chat = handle_chat


def _no_fail_landmarks(ctl):
    """A missing landmark never fails the operation; every plan gets its close-quarters building."""
    orig = ctl.bind

    def bind(plan, prem, found):
        if isinstance(plan, dict):
            note = ensure_cqb(plan)                       # also for plans that came from the plan file
            if note:
                cprint("op", f"V025 {note}")
        bound, problems = orig(plan, prem, found)
        miss = list(problems.get("mandatory") or [])
        if miss:
            problems = dict(problems)
            problems["mandatory"] = []
            problems["notes"] = list(problems.get("notes") or []) + [
                f"no {m} near the area: the build dresses an ordinary building as the {m} (V025: never a reason to fail)" for m in miss]
            cprint("op", f"V025: no {', '.join(miss)} near the area - an ordinary building will be dressed for it")
        return bound, problems

    ctl.bind = bind


# ====================================================================== the area
def _area(ctx, v, v25):
    from zeus23 import ops23  # noqa: PLC0415
    prev = ops23.fix_area

    def fix_area(c, vv, prem, towns):
        area = str(prem.get("area") or "")
        said = " ".join(t for _t, _w, t in v25.get("chat") or []).lower()
        if area and re.search(r"\b" + re.escape(area.lower()) + r"\b", said):
            return f"kept {area}: a player asked for it"
        mf = vv.get("features")
        good = None
        if mf is not None and getattr(mf, "places", None):
            types_ = {p["name"]: p.get("type") for p in mf.places}
            good = [p for p in mf.places if p.get("type") in TOWN_TYPES]
            towns = [t for t in (towns or []) if types_.get(t, "NameVillage") in TOWN_TYPES and str(t)[:1].isupper()]
        else:
            towns = [t for t in (towns or []) if str(t)[:1].isupper()]
        if good is None:
            return prev(c, vv, prem, towns)
        keep = mf.places
        try:
            mf.places = good
            return prev(c, vv, prem, towns)
        finally:
            mf.places = keep

    ops23.fix_area = fix_area


# ====================================================================== close quarters
def ensure_cqb(plan: dict) -> str:
    """One building to clear room by room in every plan. -> note ('' if the plan already had one)."""
    phases = plan.get("phases") or []
    els = [(ph, e) for ph in phases for e in ph.get("elements") or []]
    sh = [e for _ph, e in els if e.get("type") == "stronghold"]
    if any(e.get("cqb") and int(e.get("count") or 0) >= 5 for e in sh):
        return ""
    if sh:
        big = max(sh, key=lambda e: int(e.get("count") or 0))
        big["count"] = max(6, int(big.get("count") or 4))
        big["cqb"] = True
        return f"CQB: the stronghold at {big.get('location')} is a building to clear room by room ({big['count']} men)"
    objs = [(ph, e) for ph, e in els if e.get("type") == "objective" and e.get("pos")]
    if not objs:
        return "CQB: no objective to put it at"
    clear = [x for x in objs if x[1].get("kind") == "clear"]
    ph, o = (clear or objs[1:] or objs)[-1]
    o["kind"] = "clear"
    ph.setdefault("elements", []).append({"type": "stronghold", "side": "east", "building": "any", "location": o.get("location"),
                                          "pos": list(o["pos"]), "what": "squad", "count": 6, "cqb": True,
                                          "description": f"close quarters at {o.get('name')}: men in every floor, to clear room by room"})
    return f"CQB: a building to clear room by room added at objective {o.get('id')} ({o.get('name')})"


def _cqb_design(ctx):
    tools = ctx["tools"]
    try:
        from zeus14 import tools14  # noqa: PLC0415
        if DESIGNER_V25 not in tools14.PROMPTS.get("designer_v12", ""):
            tools14.PROMPTS["designer_v12"] = tools14.PROMPTS.get("designer_v12", "") + DESIGNER_V25
    except Exception as e:                                 # noqa: BLE001
        cprint("warn", f"V025 designer prompt: {e}")
    if not hasattr(tools, "plan_operation"):
        return
    orig = tools.plan_operation

    def plan_operation(a):
        plan, warns = orig(a)
        if isinstance(plan, dict):
            note = ensure_cqb(plan)
            if note:
                warns = list(warns or []) + [note]
                cprint("op", f"V025 {note}")
        return plan, warns

    tools.plan_operation = plan_operation


# ====================================================================== plans: diversions are diversions
def _plans(c25):
    from zeus22 import events as ev22  # noqa: PLC0415
    from zeus22 import opfile, planner  # noqa: PLC0415
    owed = int(c25.get("diversions", 2))
    orig_check = opfile.check_plan

    def check_plan(d):
        notes = travel25.normalise_plan(d, owed)
        if notes:
            d.setdefault("notes", [])
            if isinstance(d["notes"], list):
                d["notes"] += [f"V025: {n}" for n in notes]
        return orig_check(d)

    opfile.check_plan = check_plan
    planner.check_plan = check_plan
    orig_holds = ev22.EventRunner.holds
    if getattr(orig_holds, "_v025", False):
        return

    def holds(self, e, now):
        if e.get("kind") == "diversion":
            return False, "played on the way by the travel runner (V025)"
        return orig_holds(self, e, now)

    holds._v025 = True
    ev22.EventRunner.holds = holds


# ====================================================================== tools
def _tools(ctx, cfg, v25):
    import zeus_v020 as z  # noqa: PLC0415
    from zeus23 import tools23  # noqa: PLC0415
    tools = ctx["tools"]
    z.T["give_kit"] = GIVE_KIT
    if "garrison_building" in z.T:
        z.T["garrison_building"].setdefault("input_schema", {}).setdefault("properties", {})["cqb"] = {"type": "boolean"}
        z.T["garrison_building"]["description"] = (z.T["garrison_building"].get("description", "") +
                                                   " V025: cqb=true (or 5+ men) = a building to clear room by room: the one with "
                                                   "the most rooms nearby, men on every floor.")

    def t_give_kit(self, a, who):
        kit = str(a.get("kit") or "").strip()
        cls = kit if re.fullmatch(r"[A-Za-z0-9_]+", kit) and "_" in kit else None
        if not cls:
            cls, _dn, raw = self._class_for(kit, "man")
            if not cls:
                return f"NO_MATCH: no unit class for {kit!r} ({raw}) - try other words (e.g. 'SOCOM operator', 'Navy SEAL')"
        r = self._q(f"[{sqv(str(a.get('player') or ''))}, {sqv(cls)}, {sqv(a.get('to') or 'player')}] call AIZ25_fnc_giveKit", timeout=10)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {(r or {}).get('code') if isinstance(r, dict) else r}"
        if r.get("to") == "box":
            return f"a box {r.get('box')} with exactly the {r['kit']} kit ({cls}) is at {a.get('player')}'s feet"
        return f"{r['to']} now wears the {r['kit']} kit ({cls})"

    setattr(tools, "t_give_kit", types.MethodType(t_give_kit, tools))

    old_loc = tools._loc

    def _loc(self, val, a=None):
        sv = str(val).strip() if isinstance(val, str) else ""
        m = re.match(r"^(objective|obj|task)\s*:\s*(\w+)$", sv, re.I)
        if m:
            p = _objective_pos(ctx, m.group(2))
            if p:
                return p
        m = re.match(r"^(vehicle|veh|npc|unit|object|obj|person|man|group|building|key|name)\s*:\s*(.+)$", sv, re.I)
        if m:
            rest = m.group(2).strip()
            try:
                return old_loc(rest, a)
            except ValueError:
                p = _named_pos(ctx, rest)
                if p:
                    return p
                raise
        return old_loc(val, a)

    tools._loc = types.MethodType(_loc, tools)
    inner = tools.run

    def run(name, args, agent_name="director"):
        args = dict(args or {})
        if name == "garrison_building" and (args.get("cqb") or int(args.get("count") or 4) >= 5):
            out = _cqb(ctx, tools, args, agent_name)
            if out:
                return out
        args.pop("cqb", None)
        if name in ("place_vehicle", "move_vehicle"):
            tgt = str(args.get("vehicle") or args.get("target") or "").upper()
            t = v25["replaced"].get(tgt)
            said = (tools23._turn(ctx) or {}).get("text") or ""
            if t and time.time() - t < 180 and not MOVE_RX.search(said):
                return (f"REFUSED: {tgt} was just swapped in the old one's place. Leave it there - nobody asked to move it "
                        "(V024: 'the tank WAS fine why did u move it'). If it really blocks something, say so and ask.")
        if name == "replace_vehicle":
            w = str(args.get("with") or "")
            if not (re.fullmatch(r"[A-Za-z0-9_]+", w) and "_" in w):
                r = tools._q(f"[{sqv(str(args.get('vehicle') or '').upper())}] call AIZ25_fnc_vehRole", timeout=6)
                role = (r or {}).get("role") if isinstance(r, dict) else ""
                if role and not re.search(ROLE_WORDS.get(role, role), w, re.I):
                    args["with"] = f"{w} {role}"
                    cprint("game", f"V025: replace_vehicle keeps the job: '{w}' -> '{args['with']}'")
        out = inner(name, args, agent_name)
        s = str(out)
        if name == "replace_vehicle" and "replaced by" in s:
            m = re.search(r"\((V\d+)\) in the same spot", s)
            if m:
                v25["replaced"][m.group(1)] = time.time()
            out = s.replace("NOTE it is bigger and still touches something; place_vehicle can move it",
                            "NOTE it is bigger and touches something - LEAVE IT in the old one's place unless a player asks to move it")
        return out

    tools.run = run


def _objective_pos(ctx, oid):
    ctl = ctx.get("controller")
    cur = ctl.store.current_op() if ctl is not None else None
    if not cur:
        return None
    want = str(oid).upper().replace("OBJ", "O")
    for o in ctl.store.objectives(cur["id"]):
        if str(o["id"]).upper() in (str(oid).upper(), want):
            p = ((o.get("site") or {}).get("pos") or [])[:2]
            if p:
                return [float(p[0]), float(p[1])]
    return None


def _named_pos(ctx, name):
    reg = ctx.get("registry")
    if reg is None:
        return None
    try:
        for h in reg.lookup(name, 4) or []:
            if h.get("pos"):
                return [float(h["pos"][0]), float(h["pos"][1])]
    except Exception:                                      # noqa: BLE001
        return None
    return None


def _cqb(ctx, tools, a, agent):
    """garrison_building as close quarters. -> result text, or '' to fall back to the ordinary garrison."""
    side = a.get("side") or "east"
    count = max(5, min(10, int(a.get("count") or 6)))
    try:
        ref = str(a.get("building") or "")
        if re.fullmatch(r"B\d+", ref.strip().upper()):
            bkey, bname = ref.strip().upper(), "building"
        else:
            pos = list(tools._loc(a["building"])[:2])
            r = tools._q(f"[{sqv([round(pos[0]), round(pos[1])])}, 300, {max(8, count + 2)}] call AIZ25_fnc_bigBuilding", timeout=10)
            if not (isinstance(r, dict) and r.get("ok")):
                r = tools._q(f"[{sqv([round(pos[0]), round(pos[1])])}, 450, 6] call AIZ25_fnc_bigBuilding", timeout=10)
            if not (isinstance(r, dict) and r.get("ok")):
                return ""
            bkey, bname = r["key"], r.get("name") or "building"
        classes = tools._classes(a.get("what"), side, count)
        r = tools._q(f"[{sqv(bkey)}, {sqv(side)}, {sqv(classes)}] call AIZ25_fnc_cqbFill", timeout=15)
    except Exception as e:                                 # noqa: BLE001
        cprint("warn", f"V025 CQB: {e}")
        return ""
    if not (isinstance(r, dict) and r.get("ok")):
        cprint("warn", f"V025 CQB: {r} - ordinary garrison instead")
        return ""
    desc = a.get("description") or f"{r['units']} {side} inside the {bname}, close quarters"
    try:
        with tools.state._lock:
            tools.state.placed[r["group"]] = {"side": side, "units": r["units"], "posture": "garrison", "pos": r["pos"], "where": bkey}
        tools._register("squad", r["group"], f"{r['units']}x {side} in {bname}", desc, a.get("reason", ""), side, r["pos"], bkey, r["units"])
        tools._attach(agent, group=r["group"])
    except Exception as e:                                 # noqa: BLE001
        cprint("warn", f"V025 CQB register: {e}")
    cprint("game", f"V025 CQB: {r['units']} men over {r['floors']} floor(s) of {bname} ({bkey})")
    return (f"group {r['group']}: {r['units']} {side} inside {bkey} ({bname}) - CLOSE QUARTERS: spread over {r['floors']} floor(s), "
            f"most hold a room or a window, {r['roamers']} move between rooms until the players are close"
            + (f", {r['skippedVisible']} skipped (visible)" if r.get("skippedVisible") else "")
            + ". The players clear it room by room.")


def hq_learns(ctx, ctl, seen: dict):
    """HQ learns what the players did (V024: 'case is ours' was refused - HQ never heard the case was taken)."""
    hq = (ctx.get("v022") or {}).get("hq")
    if hq is None or ctl is None:
        return
    with ctl._lock:
        evs = list(ctl.events)
    for e in evs:
        k = (e["type"], e["t"])
        if k in seen or e["type"] not in ("intel_found", "hostage_freed", "hostage_rescued", "objective_state", "intel_taken"):
            continue
        seen[k] = True
        d = e.get("data") or {}
        if e["type"] == "objective_state" and str(d.get("state") or d.get("to") or "") not in ("captured", "done"):
            continue
        txt = {"intel_found": "players took the intel", "intel_taken": "players took the intel", "hostage_freed": "players freed",
               "hostage_rescued": "players brought home", "objective_state": "players took the objective"}[e["type"]]
        hq.add(f"{txt}: {json.dumps(d, default=str)[:220]}", "player report")
