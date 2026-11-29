"""V028 operation controller changes (playtest 2026-11-27, Operation Lost Parcel - used as an example, not tuned for).

* PREMISE: leads -> final -> (extract). Each objective names its own town; leads have no prerequisite; the final one
  waits for ANY lead (prereq_any). V024's one-task-at-a-time chain is undone for leads.
* PLAN: built by code (layout28) on measured sites, far apart, with one budget - no designer offsets, no feature
  snapping, no automatic decoration sets, no time-triggered story phases.
* TRUTH: an objective that is moved (set_objective) moves its completion check too; only the game completes a task;
  HQ can't announce the operation as over while it isn't; story items (the van, the case) exist once; every built part
  of a phase is checked in the game and rebuilt once if missing.
* operation.json is the owner's file: nothing writes into it during play (runtime briefing changes stay in memory).
* Diversions on the way stop the players, they don't murder them: no ambush / IED cards while driving.
"""
from __future__ import annotations

import difflib
import json
import math
import re
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus28 import layout28

V028_PREMISE = """
V028 STRUCTURE (the owner's rules - they override the rules above):
- Spread the operation out: every objective happens in its OWN town from TOWNS ("town": "<name>"), never two in one town.
- Start with 2 LEADS the players choose between ("lead": true, no prereq): one is an ACTION lead (search a vehicle or a
  place that has guards - a fight is likely), one is a PEOPLE lead (find and question a local who knows something - hard
  work, the locals are wary). Each lead has a "clue": the one sentence it reveals about where the final objective is.
- Then ONE FINAL objective ("prereq": [both lead ids], "prereq_any": true): rescue / clear / destroy in a building that
  must be cleared room by room - in "area".
- Optionally a last "extract" objective (prereq: the final one) back to HQ.
- Characters: the informant of the people lead, and (for a rescue) the hostage. Each has a "town".
- What HQ knows at the start is only "premise" - never the final place.
Example objective: {"id": "O1", "intent": "Search the wrecked courier van", "kind": "intel", "town": "Telos", "lead": true,
 "clue": "the driver's notes say they took him to the harbour", "prereq": []}"""

SIMILAR = 0.72


def update_obj(store, oid, o):
    """Like store.put_objective, but in place (INSERT OR REPLACE would move the task to the end of the list)."""
    store._x("UPDATE objectives SET prereq=?, site=?, success=?, optional=?, info=? WHERE operation_id=? AND id=?",
             (json.dumps(o.get("prereq") or []), json.dumps(o.get("site") or {}), json.dumps(o.get("success") or {}),
              int(bool(o.get("optional"))), json.dumps(o.get("info") or {}), oid, o["id"]))


# ====================================================================== premise
def install(ctx, cfg, v28):
    ctl = ctx.get("controller")
    if ctl is None:
        return
    c28 = cfg.get("v028") or {}
    v28["cfg"] = c28
    _premise(ctl, c28)
    _planning(ctx, ctl, c28)
    _progress(ctx, ctl)
    _deploy(ctx, ctl)
    _briefing(ctx, ctl, c28)
    _guards(ctx, ctl, c28)
    _opfile(ctx)
    _diversions(cfg)
    _markers(ctx, ctl)


V028_EVENTS = """
V028 - THESE OVERRIDE THE RULES ABOVE (the owner, after the V027 playtest: too much in one place, story told out of order):
- The operation is laid out already: two LEADS in different towns, then one FINAL site (a building to clear). Do not add
  objectives, people, vehicles or items that are already in it (one van, one informant, one case).
- 4 to 6 events in total (a twist, an atmosphere, a relief, an endgame, 2 small diversions). Anything that tells or
  depends on story progress uses "objective_done" - never "after_min".
- No reinforcements, QRF or counter-attack before the final site; at most ONE pressure event at the final site.
- Diversions on the road STOP the players (checkpoint, roadblock, herd, breakdown, refugees) - never an ambush or IED.
- hq_knows: only what HQ knows at the start (the premise). NEVER the final site - the leads reveal it.
"""


def _premise(ctl, c28):
    from zeus18 import premise as P  # noqa: PLC0415
    from zeus22 import planner  # noqa: PLC0415
    if V028_EVENTS not in planner.EVENTS_SYS:
        planner.EVENTS_SYS += V028_EVENTS
    if V028_PREMISE not in P.PREMISE_SYS:
        P.PREMISE_SYS = P.PREMISE_SYS.replace('"prereq": [], "optional": false}', '"prereq": [], "optional": false, "town": "<from TOWNS>", '
                                              '"lead": false, "prereq_any": false, "clue": "..."}') + V028_PREMISE
        P.REVISE_SYS = P.PREMISE_SYS + "\nYou get the previous idea and the admin's change request: return the full revised JSON."
    orig_clean = P.clean_premise
    if getattr(orig_clean, "_v028", False):
        return

    def clean_premise(p, towns):
        out, probs = orig_clean(p, towns)
        raw = {str(o.get("id") or "").upper(): o for o in (p or {}).get("objectives") or [] if isinstance(o, dict)}
        tl = {t.lower(): t for t in towns or []}
        for o in out.get("objectives") or []:
            r = raw.get(o["id"]) or {}
            t = str(r.get("town") or "").strip()
            if t:
                o["town"] = tl.get(t.lower(), t)
            if r.get("clue"):
                o["clue"] = str(r["clue"])[:200]
            if r.get("lead"):
                o["lead"] = True
            if r.get("prereq_any"):
                o["prereq_any"] = True
        rawc = {str(c.get("name") or "").lower(): c for c in (p or {}).get("characters") or [] if isinstance(c, dict)}
        for c in out.get("characters") or []:
            t = str((rawc.get(c["name"].lower()) or {}).get("town") or "").strip()
            if t:
                c["town"] = tl.get(t.lower(), t)
        unchain(out)
        return out, probs

    clean_premise._v028 = True
    P.clean_premise = clean_premise


def unchain(prem: dict):
    """V024 chained every objective after the one before; V028 leads start together and the final waits for ANY lead."""
    objs = prem.get("objectives") or []
    leads = [o for o in objs if o.get("lead")]
    if not leads:
        return
    ids = [o["id"] for o in leads]
    for o in leads:
        o["prereq"] = []
    for o in objs:
        if o.get("lead"):
            continue
        if o.get("prereq_any") or (set(o.get("prereq") or []) & set(ids)):
            o["prereq"], o["prereq_any"] = list(ids), True
            break


# ====================================================================== planning: the layout replaces the designer
class LiveEnv(layout28.Env):
    def __init__(self, ctx, ctl, prem, c28):
        self.ctx, self.ctl = ctx, ctl
        st = ctx.get("state")
        self.hq = list(ctl._hq()[:2]) if ctl._hq() else None
        try:
            self.players = max(1, len([p for p in st.players() if p.get("name")]))
        except Exception:                                  # noqa: BLE001
            self.players = 1
        self.players = max(self.players, int(c28.get("min_players_budget", 1)))
        names = []
        try:
            for d, n, ty, _p, _b in st.places_near(self.hq or ctl._area_pos(prem), 30):
                if str(ty) in ("NameVillage", "NameCity", "NameCityCapital") and d <= float(c28.get("max_town_km", 7)) * 1000:
                    names.append(n)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V028 towns: {e}")
        self.towns = names
        self._pos: dict = {}

    def town_pos(self, name):
        if not name:
            return None
        if name not in self._pos:
            try:
                p = self.ctx["state"].resolve(name)
                self._pos[name] = list(p[:2]) if p else None
            except Exception:                              # noqa: BLE001
                self._pos[name] = None
        return self._pos[name]

    def sites(self, pos, purpose, n=6, min_m=0, max_m=600):
        db = self.ctx.get("sites")
        if db is None:
            return []
        try:
            return db.query(pos, purpose, n=n, min_m=min_m, max_m=max_m)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V028 sites: {e}")
            return []

    def use(self, site_id, by):
        db = self.ctx.get("sites")
        if db is not None and site_id:
            try:
                db.mark_used(site_id, f"op {by}")
            except Exception:                              # noqa: BLE001
                pass


def _planning(ctx, ctl, c28):
    tools = ctx["tools"]
    orig_args = ctl._designer_args

    def designer_args(prem):
        a = orig_args(prem)
        a["_premise"] = prem
        return a

    ctl._designer_args = designer_args
    orig_plan = getattr(tools, "plan_operation", None)

    def plan_operation(a):
        prem = a.get("_premise")
        if not c28.get("layout", True) or not isinstance(prem, dict):
            return orig_plan({k: v for k, v in a.items() if k != "_premise"}) if orig_plan else (None, ["no designer"])
        try:
            plan, notes = layout28.build(prem, LiveEnv(ctx, ctl, prem, c28), float(c28.get("min_site_gap_m", 800)))
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V028 layout failed ({type(e).__name__}: {e}) - the old designer makes this plan")
            return orig_plan({k: v for k, v in a.items() if k != "_premise"}) if orig_plan else (None, [str(e)])
        sites = "; ".join(f"{k} {v['town']}" for k, v in plan["sites"].items())
        cprint("op", f"V028 layout: {sites} | {layout28.enemy_count(plan)} enemies for {plan['budget']} | "
                     f"closest sites {int(layout28.site_gaps(plan))} m apart" + (f" | {'; '.join(notes)}" if notes else ""))
        return plan, notes

    tools.plan_operation = plan_operation
    from zeus23 import ops23  # noqa: PLC0415
    orig_snap = ops23.snap_to_features
    if not getattr(orig_snap, "_v028", False):
        def snap(c, vv, plan, area):
            if isinstance(plan, dict) and plan.get("_v028"):
                return []                                  # the layout put everything on measured spots already
            return orig_snap(c, vv, plan, area)

        snap._v028 = True
        ops23.snap_to_features = snap

    orig_graph = ctl._store_graph

    def store_graph(oid, plan, prem):
        r = orig_graph(oid, plan, prem)
        if isinstance(plan, dict) and plan.get("_v028"):
            fix_graph(ctl, oid, plan, prem)
        return r

    ctl._store_graph = store_graph


def fix_graph(ctl, oid, plan, prem):
    """After the controller stored the objectives/elements: no extra decoration sets, tight search radius, prereq_any."""
    for e in ctl.store.elements(oid):
        if e["role"] == "set" and e["spec"].get("_added"):
            ctl.store.update_element(oid, e["id"], build="skip", required=0, why="V028: no automatic decoration")
    leads = [o["id"] for o in prem.get("objectives") or [] if o.get("lead")]
    raw = {o["id"]: o for o in prem.get("objectives") or []}
    for o in ctl.store.objectives(oid):
        changed = False
        s = o.get("success") or {}
        if s.get("type") == "search_near" and float(s.get("r", 250)) > 80:
            s["r"] = 60
            changed = True
        if (raw.get(o["id"]) or {}).get("prereq_any") and leads:
            o["prereq"] = list(leads)
            o["info"] = dict(o.get("info") or {}, prereq_any=True)
            changed = True
        if (raw.get(o["id"]) or {}).get("lead"):
            o["info"] = dict(o.get("info") or {}, lead=True)
            o["prereq"] = []
            changed = True
        if changed:
            o["success"] = s
            update_obj(ctl.store, oid, o)


# ====================================================================== progress: triggers, ANY-lead, verification
def _progress(ctx, ctl):
    orig_due = ctl._trigger_due

    def trigger_due(op, spec):
        trig = str(spec.get("_trigger") or "start")
        kind, _, arg = trig.partition(":")
        if kind in ("after_any", "after_all"):
            want = [x.strip().upper() for x in arg.split(",") if x.strip()]
            done = {o["id"] for o in ctl.store.objectives(op["id"]) if o["status"] == "done"}
            return (any(w in done for w in want) if kind == "after_any" else all(w in done for w in want)) if want else True
        return orig_due(op, spec)

    ctl._trigger_due = trigger_due
    orig_eval = ctl.evaluate_objectives

    def evaluate_objectives(op):
        any_lead(ctl, op["id"])
        orig_eval(op)
        any_lead(ctl, op["id"])

    ctl.evaluate_objectives = evaluate_objectives
    orig_active = ctl._step_active

    def step_active(op):
        orig_active(op)
        try:
            check_built(ctx, ctl, op)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V028 check: {e}")

    ctl._step_active = step_active


def any_lead(ctl, oid):
    """The final waits for ANY lead: when one is done, the others become optional (they stay playable)."""
    objs = ctl.store.objectives(oid)
    done = {o["id"] for o in objs if o["status"] == "done"}
    for o in objs:
        if not (o.get("info") or {}).get("prereq_any"):
            continue
        hit = [p for p in o["prereq"] if p in done]
        if not hit:
            continue
        if o["prereq"] != hit:
            o["prereq"] = hit[:1]
            update_obj(ctl.store, oid, o)
            cprint("op", f"V028: lead {hit[0]} done -> {o['id']} '{o['name'][:40]}' is unlocked")
        for x in objs:
            if (x.get("info") or {}).get("lead") and x["id"] not in done and not x["optional"]:
                x["optional"] = True
                x["info"] = dict(x.get("info") or {}, lead_left=True)
                update_obj(ctl.store, oid, x)


def check_built(ctx, ctl, op):
    """Every part built during play is looked for in the game (V018 only verified the start). Missing -> rebuilt once."""
    oid = op["id"]
    now = time.time()
    for e in ctl.store.elements(oid):
        if e["build"] != "built" or e["verify"] != "unverified" or e["role"] not in ("vehicle", "hostage", "stronghold", "intel",
                                                                                     "civilians", "objective", "force"):
            continue
        if now - float(e.get("updated") or now) < 12:
            continue                                       # the game needs a moment to register it
        ok, why = ctl.verify_element(oid, e)
        if e["role"] == "vehicle" and ok:
            ok = bool([k for k in e["keys"] if k.startswith("V")]) and any(x.get("exists") and x.get("alive")
                                                                           for x in ctl._entities([k for k in e["keys"] if k.startswith("V")]))
            why = why or ("vehicle not in the game" if not ok else "")
        if ok:
            ctl.store.update_element(oid, e["id"], verify="verified")
            continue
        n = int(e["spec"].get("_repairs", 0))
        if n >= 1:
            ctl.store.update_element(oid, e["id"], verify="failed", why=f"V028: still missing after a rebuild ({why})")
            cprint("warn", f"V028: {e['role']} {e['id']} is missing in the game ({why}) - not rebuilt again")
            continue
        spec = dict(e["spec"], _repairs=n + 1)
        ctl.store.update_element(oid, e["id"], spec=spec, build="planned", why=f"V028 rebuild: {why}")
        cprint("warn", f"V028: {e['role']} {e['id']} was not found in the game ({why}) - building it once more")


# ====================================================================== deploy: the story vehicle, informants who stay put
def _deploy(ctx, ctl):
    orig = ctl._deploy_one
    tools = ctx["tools"]

    def deploy_one(el):
        spec = el["spec"]
        if el["role"] == "vehicle":
            return deploy_vehicle(tools, spec)
        out = orig(el)
        if el["role"] == "civilians" and spec.get("_stay") and spec.get("informant_name") and not str(out).startswith(("FAILED", "REFUSED")):
            try:
                key = character_key(ctx, spec["informant_name"])
                if key:
                    r = tools.run("puppet", {"npc": key, "state": "idle"}, "controller18")
                    out = f"{out} | informant {key} stays put: {str(r)[:60]}"
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V028 informant: {e}")
        return out

    ctl._deploy_one = deploy_one


def deploy_vehicle(tools, spec) -> str:
    loc = spec.get("site") or list(spec["pos"][:2])
    a = {"what": spec["what"], "location": loc, "crew": "none", "side": "civilian", "description": spec.get("description") or "story vehicle",
         "reason": "V028 story vehicle"}
    if spec.get("heading") is not None:
        a["direction"] = float(spec["heading"])
    out = str(tools.run("spawn_vehicle", a, "controller18"))
    if out.startswith(("FAILED", "REFUSED", "INVALID", "NO_")) and spec.get("site"):
        a["location"] = list(spec["pos"][:2])
        out = str(tools.run("spawn_vehicle", a, "controller18"))
    m = re.search(r"key (V\d+)", out)
    if not m:
        return out if out.startswith(("FAILED", "REFUSED", "INVALID")) else f"FAILED: no vehicle key ({out[:120]})"
    key = m.group(1)
    intel = spec.get("intel") or {}
    if intel.get("text"):
        ia = {"location": key, "item": intel.get("item") or "documents", "title": intel.get("title") or "Papers",
              "text": intel["text"], "hidden_in": intel.get("hidden_in") or "in the glovebox",
              "description": f"{intel.get('title')} {intel.get('hidden_in') or ''} of {key}"}
        if intel.get("reveal_pos"):
            ia["reveals"] = list(intel["reveal_pos"][:2])
        r = str(tools.run("place_intel", ia, "controller18"))
        out = f"{out} | intel: {r[:160]}"
    return out


def character_key(ctx, name) -> str:
    reg = ctx.get("registry")
    if reg is None or not name:
        return ""
    try:
        with reg._lock:
            r = reg.con.execute("SELECT key FROM characters WHERE lower(name)=? ORDER BY rowid DESC LIMIT 1", (str(name).lower(),)).fetchone()
        return str(r[0]) if r and r[0] else ""
    except Exception:                                      # noqa: BLE001
        return ""


# ====================================================================== the general's briefing
def general_briefing(op, plan: dict, prem: dict, hq, general: str) -> dict:
    """What HQ knows (the premise - never the final place), today's goal, the leads, and the players' choices."""
    leads = plan.get("leads") or []
    known = str(prem.get("premise") or plan.get("story") or "").strip()
    goal = str(prem.get("player_goal") or "").strip()
    opts = []
    for i, ld in enumerate(leads):
        tag = "A" if i == 0 else "B" if i == 1 else str(i + 1)
        kind = "expect guards" if ld.get("kind") == "fight" else "the locals are wary - it takes talking"
        opts.append(f"Lead {tag}: {ld['intent']} in {ld['where']} ({kind}).")
    choice = ("Your call: either lead gets you there. Go now, or wait for dusk or night. Go loud, go quiet (stealth), or "
              "undercover in civilian clothes and a civilian car. Tell Overlord.")
    text = "\n".join([f"{op['name']}", "", "WHAT HQ KNOWS", known, "", "TODAY'S OBJECTIVE", goal, "", "LEADS"] + opts + ["", "OPTIONS", choice])
    spoken = [f"{general}: Listen up. {first_sentence(known)}",
              f"{general}: Today: {first_sentence(goal)}"]
    if len(leads) >= 2:
        spoken.append(f"{general}: Two leads - {leads[0]['town']}, or the locals in {leads[1]['town']}. Your call.")
    elif leads:
        spoken.append(f"{general}: Start in {leads[0]['town']}.")
    spoken.append(f"{general}: Now, or after dark. Loud, quiet, or undercover. Tell Overlord.")
    return {"text": text, "spoken": spoken, "title": f"Briefing - {op['name']}"}


def first_sentence(t: str) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    return (m.group(1) if m else t)[:200]


def _briefing(ctx, ctl, c28):
    general = str(c28.get("general_name") or "General Harlan")
    tools = ctx["tools"]
    orig_brief = ctl.briefing

    def briefing(op):
        plan = op.get("plan") or {}
        if not plan.get("_v028"):
            return orig_brief(op)
        prem = (op.get("contract") or {}).get("premise") or {}
        b = general_briefing(op, plan, prem, ctl._hq(), general)
        try:
            r = tools._q(f"[{sqv(b['title'])}, {sqv(b['text'])}] call AIZ28_fnc_diary", timeout=6)
            cprint("op", f"V028 briefing written to the map's Briefing page: {r}")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V028 briefing page: {e}")
        ctx.setdefault("v028", {})["briefing"] = b
        return b["spoken"]

    ctl.briefing = briefing


# ====================================================================== guards
DONE_RX = re.compile(r"\b(operation|op|job|mission)\b[^.!?]{0,40}\b(closed|complete[d]?|done|over|finished|accomplished|a success)\b|"
                     r"\b(job done|mission accomplished|that's a wrap|op is over)\b", re.I)


def _guards(ctx, ctl, c28):
    tools = ctx["tools"]
    inner = tools.run
    last_player = ctx.setdefault("v028", {}).setdefault("last_player_text", {})

    def run(name, args, agent_name="director"):
        a = dict(args or {})
        refused = None
        try:
            refused = check(ctx, ctl, name, a, agent_name, last_player)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V028 guard {name}: {e}")
        if refused:
            cprint("warn", f"V028 rule: {name} -> {refused[:160]}")
            return refused
        out = inner(name, args, agent_name)
        if name == "set_objective" and not str(out).startswith(("REFUSED", "FAILED", "INVALID")):
            try:
                sync_objective(ctx, ctl, a, str(out))
            except Exception as e:                         # noqa: BLE001
                cprint("warn", f"V028 objective sync: {e}")
        return out

    tools.run = run
    chat = ctx.get("chat")
    if chat is not None and not getattr(chat, "_v028_push", False):
        orig_push = chat.push

        def push(who, text, channel):
            last_player["t"], last_player["text"], last_player["who"] = time.time(), str(text or ""), who
            return orig_push(who, text, channel)

        chat.push, chat._v028_push = push, True


GOD = ("controller18", "comms18", "designer", "operator", "console")


def _op_objectives(ctl):
    cur = ctl.store.current_op()
    if not cur or cur.get("state") not in ("ACTIVE", "READY", "VERIFYING", "BUILDING"):
        return None, []
    return cur, ctl.store.objectives(cur["id"])


def check(ctx, ctl, name, a, who, last_player) -> str | None:
    if who in GOD:
        return None
    cur, objs = _op_objectives(ctl)
    if name == "set_objective" and cur is not None:
        oid = str(a.get("id") or "").upper()
        mine = match_objective(objs, oid)
        if mine is not None and a.get("state") in ("captured", "lost"):
            return (f"REFUSED: '{mine['name']}' is a task of {cur['name']} - only the game completes it (when the players really do it). "
                    f"Tell them what is left instead.")
        if mine is None and re.fullmatch(r"O\d+", oid) and a.get("state") == "captured":
            return "REFUSED: don't invent finished tasks - the operation's own tasks complete by themselves."
    if name in ("radio", "gm_say") and cur is not None and cur.get("state") == "ACTIVE":
        main = [o for o in objs if not o["optional"]]
        if DONE_RX.search(str(a.get("message") or "")) and main and not all(o["status"] in ("done", "failed") for o in main):
            left = "; ".join(o["name"][:50] for o in main if o["status"] not in ("done", "failed"))
            return f"REFUSED: the operation is NOT over - still open: {left}. Say what is left, not that it is done."
    if name == "request_operation" and str(who).startswith("chat"):
        from zeus18 import premise as P  # noqa: PLC0415
        txt = str(last_player.get("text") or "")
        if time.time() - float(last_player.get("t") or 0) > 180 or not P.is_op_request(txt):
            return ("REFUSED: the player did not ask for an operation (a radio check is not a request). Answer him; operations "
                    "start when someone asks for one.")
    if name in ("place_intel", "spawn_vehicle") and cur is not None and cur.get("state") == "ACTIVE":
        dup = story_duplicate(ctx, ctl, cur, name, a)
        if dup:
            return dup
    return None


def match_objective(objs, oid):
    oid = str(oid or "").upper()
    for o in objs:
        po = str((o.get("site") or {}).get("plan_objective") or "").upper()
        if oid and (oid == o["id"].upper() or oid == po):
            return o
    return None


def sync_objective(ctx, ctl, a, out):
    """The task marker moved -> its completion check moves with it (the V027 op stalled 13 minutes on a sea position)."""
    cur, objs = _op_objectives(ctl)
    if cur is None:
        return
    o = match_objective(objs, a.get("id"))
    if o is None:
        return
    m = re.search(r"at \[(-?\d+(?:\.\d+)?), (-?\d+(?:\.\d+)?)", out)
    if not m:
        return
    pos = [round(float(m.group(1))), round(float(m.group(2)))]
    old = (o.get("site") or {}).get("pos")
    if old and math.dist(old[:2], pos) < 30:
        return
    o["site"] = dict(o.get("site") or {}, pos=pos)
    s = dict(o.get("success") or {})
    if s.get("pos") and s.get("type") in ("search_near", "players_near"):
        s["pos"] = pos
        o["success"] = s
    update_obj(ctl.store, cur["id"], o)
    cprint("op", f"V028: task {o['id']} moved to {pos} - its completion check moved with it")


def _words(t) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", str(t).lower()) if w not in {"the", "and", "with", "inside", "behind", "seat", "from"}}


def story_duplicate(ctx, ctl, cur, name, a) -> str | None:
    """The van, the case, the notebook exist once. A second one is refused - point the players to the real one."""
    reg = ctx.get("registry")
    want = _words(" ".join(str(a.get(k) or "") for k in ("title", "item", "description", "what", "text")))
    for e in ctl.store.elements(cur["id"]):
        if e["build"] != "built":
            continue
        sp = e["spec"]
        if name == "place_intel" and e["role"] in ("intel", "vehicle"):
            it = sp.get("intel") if e["role"] == "vehicle" else sp
            if not it:
                continue
            have = _words(" ".join(str(it.get(k) or "") for k in ("title", "item")))
            same_item = bool(have & want & {"laptop", "case", "briefcase", "notebook", "papers", "documents", "drive", "phone", "ledger", "codes"})
            if same_item or difflib.SequenceMatcher(None, str(it.get("title", "")).lower(), str(a.get("title", "")).lower()).ratio() > SIMILAR:
                where = _where(reg, e["keys"])
                return (f"REFUSED: '{it.get('title')}' already exists ({where}). One story item = one object: point the players "
                        f"to it (or move it) instead of making a second one.")
        if name == "spawn_vehicle" and e["role"] == "vehicle":
            word = str(sp.get("word") or "")
            if word and word in want:
                where = _where(reg, e["keys"])
                return (f"REFUSED: the story's {word} already exists ({where}). Point the players to it; don't spawn a second one.")
    return None


def _where(reg, keys) -> str:
    for k in keys or []:
        e = reg.entity(k) if reg is not None else None
        if e and e.get("x") is not None:
            return f"{k} at [{round(e['x'])}, {round(e['y'])}], state {e.get('state')}"
    return ", ".join(keys or []) or "built by the plan"


# ====================================================================== operation.json stays the owner's
def _opfile(ctx):
    from zeus22 import opfile  # noqa: PLC0415
    if getattr(opfile.OperationFile.update_briefing, "_v028", False):
        return

    def update_briefing(self, text, why):
        text = str(text or "").strip()
        if not text:
            return "INVALID: empty briefing"
        self.data.setdefault("_live", {})
        self.data["briefing_live"] = text[:1500]
        try:
            live = self.path.with_name("operation_live.json")
            live.write_text(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M"), "why": str(why or "")[:200], "briefing": text[:1500]},
                                       indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:                                  # noqa: BLE001
            pass
        return "briefing updated for this session (operation.json - the owner's file - is not changed)"

    update_briefing._v028 = True
    opfile.OperationFile.update_briefing = update_briefing


# ====================================================================== diversions stop you, they don't kill you
def _diversions(cfg):
    from zeus25 import travel25  # noqa: PLC0415
    for card in ("ambush_ahead", "ied"):
        if card in travel25.CAR_CARDS:
            travel25.CAR_CARDS.remove(card)


# ====================================================================== the map: every open lead is shown
def _markers(ctx, ctl):
    from zeus24 import app24  # noqa: PLC0415

    def progress_markers(start, done, cur, cur_name):
        op = ctl.store.current_op()
        if not op or not (op.get("plan") or {}).get("_v028"):
            return _prev(start, done, cur, cur_name)
        items = []
        objs = ctl.store.objectives(op["id"])
        act = [o for o in objs if o["status"] == "active" and not o["optional"] and (o.get("site") or {}).get("pos")]
        leads = [o for o in act if (o.get("info") or {}).get("lead")]
        for i, o in enumerate(act[:3]):
            p = o["site"]["pos"]
            tag = (f"Lead {'AB'[leads.index(o)] if leads.index(o) < 2 else leads.index(o) + 1}: " if o in leads and len(leads) > 1 else "")
            items.append([f"aiz11_v24_cur_{i}", "ICON", "mil_objective", "ColorRed", [round(p[0]), round(p[1])], [1, 1],
                          (tag + o["name"])[:30], 1, "Solid", 0])
        return items

    _prev = app24.progress_markers
    app24.progress_markers = progress_markers
