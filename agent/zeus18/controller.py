"""V018 OPERATION CONTROLLER: one owner for the whole life of an operation, persisted in the OpStore.

    RECEIVED request -> DRAFT -> AWAITING_ADMIN (premise shown, admin says go / changes) -> PLANNING (designer + site
    and character binding) -> BUILDING (one idempotent job per element, critical first) -> VERIFYING (entity / name /
    objective / marker checks, optional camera) -> READY (briefing from verified bindings) -> ACTIVE (deferred phases,
    objective predicates, fallbacks) -> DEBRIEF -> ARCHIVED.      Side states: PAUSED, REPAIRING, FAILED, CANCELLED.

Why (V016 playtest): an operation asked for in chat was "approved" by a 3-action consult and then nothing happened for
20 minutes; the brief named a church that was a house, a baker and "Marek" who never existed, and "marked on your map"
for a marker that had been skipped. Here:
  * chat, console, @zeus and the Director's design_operation all enter ONE durable queue (requests table);
  * every reply about it is persisted in the outbox first and delivered with a receipt;
  * long setup runs here, step by step, not inside a chat turn; a restart resumes from the store;
  * a world change is a job with an idempotency key; an ambiguous bridge timeout is reconciled through the mission's
    key sequence (AIZ5_keySeq) before anything is spawned again;
  * READY needs every critical start element built AND verified; the briefing only states verified bindings.
Model calls: the premise (1, +1 per revision) and the existing designer (1). Everything else is code.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time

from . import binding as B
from . import premise as P
from .comms import where_text

KEY_RX = re.compile(r"\b([PVNCKOTB]\d{1,6})\b")
AMBIGUOUS = re.compile(r"no answer in time|no reply|mission busy|timed? ?out", re.I)
BAD = ("REFUSED", "INVALID", "FAILED", "NO_", "NOT_", "NOT ", "tool error", "UNKNOWN", "DOES_NOT_FIT", "NOTHING")
CRITICAL_TYPES = {"objective", "hostage", "stronghold", "composition", "intel", "civilians"}
SKIP_BUILD = {"radio", "hint"}                 # start-phase messages: the code-made briefing replaces them
LIVE_STATES = {"DRAFT", "AWAITING_ADMIN", "PLANNING", "BUILDING", "VERIFYING", "REPAIRING", "READY", "ACTIVE", "PAUSED", "DEBRIEF"}
DEFAULTS = {"confirm_premise": True, "auto_launch": True, "tick_s": 2.0, "max_setup_model_calls": 5, "max_job_attempts": 2,
            "approval_reminder_s": 180, "approval_expire_s": 1800, "landmark_radius_m": 1500, "bind_max_m": 900,
            "roster_every_s": 15, "files_dir": "operations", "max_area_km": 3.5, "campaign_id": "default"}


class OperationController:
    def __init__(self, ctx, cfg, store, outbox, log=None):
        self.ctx, self.cfg, self.store, self.out = ctx, cfg, store, outbox
        self.log = log or (lambda *a: None)
        self.c = dict(DEFAULTS, **(cfg.get("operations") or {}))
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self.events: list = []                  # typed mission events (hostage_rescued, intel_found, killed, objective_state...)
        self._roster_t = 0.0
        self._reminded: dict = {}
        self.marker_names: dict = {}            # name -> {"pos", "kind", "verified": t}
        self.session = time.strftime("S%Y%m%d_%H%M%S")
        self.calls = 0

    # ================================================================== entry points
    def is_admin(self, who: str) -> bool:
        w = str(who or "")
        if w in ("operator", "console") or w.startswith("operator"):
            return True
        if w in (self.cfg.get("admins") or []) or w in (self.c.get("admins") or []):
            return True
        v = self.ctx.get("vision")
        try:
            host = v._host() if v is not None and hasattr(v, "_host") else ""
        except Exception:  # noqa: BLE001
            host = ""
        return bool(host) and w == host

    def request(self, text: str, who: str, channel: str = "", source: str = "chat", area: str = "", premise: dict | None = None,
                approved: bool = False) -> tuple[str, str]:
        """Persist the request, persist the acknowledgement, start (or queue) the operation. -> (request id, ack text)."""
        rid = self.store.add_request(who, channel, source, text)
        cur = self.store.current_op()
        if cur and cur["state"] == "AWAITING_ADMIN" and self.is_admin(who):
            self.store.set_request(rid, "RUNNING", cur["id"], "treated as a change to the waiting premise")
            ack = self.revise(cur["id"], text, who)
            return rid, ack
        if cur:
            self.store.set_request(rid, "QUEUED", None, f"waits for {cur['id']} ({cur['state']})")
            ack = (f"Noted - {cur['name'] or 'an operation'} is {self._state_words(cur['state'])} right now. Your request is queued and "
                   f"starts when this one ends (or an admin can cancel it).")
            self.out.say(ack, self._voice(channel), who if channel != "side" else "all", rid)
            return rid, ack
        contract = {"request": text, "requested_by": who, "area_hint": area, "premise": premise or {}, "source": source}
        oid = self.store.add_operation("", contract, self.session, self.c["campaign_id"])
        if premise and approved:
            self.store.update_op(oid, approved_by=f"file:{who}")
        self.store.set_request(rid, "WAITING_FOR_APPROVAL" if self.c["confirm_premise"] and not approved else "QUEUED", oid)
        ack = ("Got it - I'm putting an operation together. I'll show you the idea first and build it once an admin says go."
               if self.c["confirm_premise"] and not approved else "Got it - building the operation now. I'll tell you when it's ready.")
        self.out.say(ack, self._voice(channel), who if channel != "side" else "all", rid, oid)
        self.log("op", f"request {rid} from {who} via {source}: {text[:100]} -> {oid}")
        return rid, ack

    def handle_chat(self, who: str, text: str, channel: str) -> str | None:
        """Called before the chat models. Approvals, cancels, changes to a waiting premise, and new op requests are
        handled here (code, $0). -> the reply that was queued, or None (not ours)."""
        cur = self.store.current_op()
        t = str(text or "").strip()
        if cur and self.is_admin(who):
            if cur["state"] == "AWAITING_ADMIN":
                if P.APPROVE_RX.match(t):
                    return self.approve(cur["id"], who)
                if P.CANCEL_RX.search(t):
                    return self.cancel(cur["id"], who, "admin said no")
                if len(t) > 8 and P.CHANGE_RX.search(t):
                    return self.revise(cur["id"], t, who)
            elif cur["state"] == "READY" and P.APPROVE_RX.match(t):
                return self.launch(cur["id"], who)
            elif P.CANCEL_RX.search(t) and re.search(r"\b(op|operation|mission)\b", t, re.I):
                return self.cancel(cur["id"], who, f"cancelled by {who}")
        last = self.recent_failed()
        if not cur and last and self.is_admin(who):
            if P.RETRY_RX.search(t) or (self.mentions(last, t) and (P.CHANGE_RX.search(t) or P.is_op_request(t))
                                        and not P.STATUS_RX.search(t) and not re.search(r"\b(new|another|different)\b", t, re.I)):
                return self.retry(last, t, who, channel)
        if P.is_op_request(t):
            _rid, ack = self.request(t, who, channel, "chat")
            return ack
        if P.STATUS_RX.search(t) and re.search(r"\b(op|operation|mission|ready|done|built|building|stuck)\b", t, re.I):
            line = self.status_line()
            self.out.say(line, self._voice(channel), who)
            return line
        return None

    def recent_failed(self, within_s=1800):
        """The latest operation if it FAILED / was CANCELLED in the last 30 min and nothing newer exists."""
        ops = self.store.ops(1)
        if not ops or ops[0]["state"] not in ("FAILED", "CANCELLED") or time.time() - float(ops[0]["updated"]) > within_s:
            return None
        return ops[0]

    @staticmethod
    def mentions(op, text) -> bool:
        """Does a message talk about this (failed) operation? Its own story words, e.g. 'bakery'."""
        prem = (op.get("contract") or {}).get("premise") or {}
        words = {w.lower() for w in re.findall(r"[A-Za-z]{5,}", f"{prem.get('title', '')} {prem.get('premise', '')} {op.get('name', '')}")}
        words -= {"operation", "about", "their", "there", "which", "while", "where", "players", "player", "enemy", "local", "their"}
        said = {w.lower() for w in re.findall(r"[A-Za-z]{5,}", str(text))}
        return bool(re.search(r"\b(op|operation|mission)\b", str(text), re.I)) or len(words & said) >= 1

    def retry(self, last, text, who, channel="", source="chat") -> str:
        """Try a failed operation again: same request + the admin's change. The previous idea is the starting point."""
        c = dict(last["contract"] or {})
        prem = dict(c.get("premise") or {})
        change = str(text).strip()
        req = f"{c.get('request', '')} | before it failed ({last.get('reason', '')[:120]}); change: {change}"
        rid, ack = self.request(req[:600], who, channel, source)
        cur = self.store.current_op()
        if cur and prem:
            new = cur["contract"]
            new["drop_mandatory"] = list(prem.get("mandatory") or [])     # what failed last time is not required again
            prem["mandatory"] = []
            new["premise_seed"] = prem
            new["change"] = change
            self.store.update_op(cur["id"], contract=new)
        return ack

    def last_line(self) -> str:
        ops = self.store.ops(1)
        if not ops:
            return "No operation has been requested yet."
        o = ops[0]
        if o["state"] in ("FAILED", "CANCELLED"):
            return (f"No operation is running. The last one ('{o['name'] or 'unnamed'}') {o['state'].lower()}: {o['reason'][:160]}. "
                    f"An admin can say 'retry' or tell me what to change.")
        if o["state"] == "ARCHIVED":
            return f"No operation is running. The last one ('{o['name']}') is finished."
        return self.status_line()

    def approve(self, oid, who) -> str:
        op = self.store.op(oid)
        if not op or op["state"] != "AWAITING_ADMIN":
            return "Nothing is waiting for approval."
        self.store.update_op(oid, approved_by=who)
        self._transition(oid, "PLANNING", f"approved by {who}")
        for r in self._requests_of(oid):
            self.store.set_request(r["id"], "RUNNING")
        msg = "Approved - building it now. Wait at HQ; I'll brief you when everything is really in place."
        self.out.say(msg, "zeus", "all", operation_id=oid)
        return msg

    def launch(self, oid, who) -> str:
        op = self.store.op(oid)
        if not op or op["state"] != "READY":
            return "Nothing is ready to launch."
        self._go_active(op, who)
        return "Launched."

    def cancel(self, oid, who, why="") -> str:
        op = self.store.op(oid)
        if not op:
            return "No operation to cancel."
        self._transition(oid, "CANCELLED", why or f"cancelled by {who}")
        for r in self._requests_of(oid):
            self.store.set_request(r["id"], "CANCELLED", note=why)
        runner = self.ctx.get("phases")
        if runner is not None and getattr(runner, "controlled", False):
            runner.clear()
            runner.controlled = False
        msg = f"Operation {op['name'] or ''} cancelled.".replace("  ", " ")
        self.out.say(msg, "zeus", "all", operation_id=oid)
        return msg

    def revise(self, oid, text, who) -> str:
        op = self.store.op(oid)
        if not op:
            return "Nothing to change."
        c = op["contract"]
        prev = c.get("premise") or {}
        c["calls"] = int(c.get("calls", 0)) + 1
        new = self._premise_call(P.REVISE_SYS, {"PREVIOUS": prev, "CHANGE_REQUEST": text, **self._discovery_payload(c)})
        if not new:
            msg = "I couldn't rework the idea just now - say 'go' to build the current one, or try the change again."
            self.out.say(msg, "zeus", who, operation_id=oid)
            return msg
        c["premise"] = new
        c.setdefault("revisions", []).append({"by": who, "text": text[:200], "t": time.time()})
        self.store.update_op(oid, contract=c, name=new.get("title", ""), bump=True)
        msg = f"Updated idea - {P.summary(new)} Say 'go' to build it, or tell me what to change."
        self.out.say(msg[:380], "zeus", "all", operation_id=oid)
        self._reminded[oid] = time.time()
        return msg

    # ================================================================== views for other parts
    def state_name(self) -> str:
        cur = self.store.current_op()
        return cur["state"] if cur else ""

    def current(self):
        return self.store.current_op()

    def status_line(self) -> str:
        cur = self.store.current_op()
        if not cur:
            return "No operation is running or being prepared."
        els = self.store.elements(cur["id"])
        built = sum(1 for e in els if e["build"] in ("built", "verified"))
        crit = [e for e in els if e["required"] and e["spec"].get("_phase_start")]
        ok = sum(1 for e in crit if e["verify"] == "verified")
        st = cur["state"]
        if st == "AWAITING_ADMIN":
            return f"{cur['name'] or 'The operation'} is waiting for an admin to say go."
        if st in ("PLANNING", "DRAFT"):
            return f"{cur['name'] or 'The operation'} is being planned."
        if st in ("BUILDING", "VERIFYING", "REPAIRING"):
            return f"{cur['name']} is being built: {built} of {len(els)} parts placed, {ok} of {len(crit)} key parts checked."
        if st == "READY":
            return f"{cur['name']} is ready."
        if st == "ACTIVE":
            objs = self.store.objectives(cur["id"])
            done = [o for o in objs if o["status"] == "done"]
            return f"{cur['name']} is running: {len(done)} of {len(objs)} objectives done."
        return f"{cur['name']}: {self._state_words(st)}."

    def view(self, role="director") -> str:
        cur = self.store.current_op()
        if not cur:
            last = self.recent_failed(600)
            return f"OPERATION: none running. {self.last_line()}" if last else ""
        lines = [f"OPERATION {cur['id']} '{cur['name']}' state {cur['state']} rev {cur['revision']}: {self.status_line()}"]
        prem = (cur["contract"] or {}).get("premise") or {}
        if prem and cur["state"] in ("READY", "ACTIVE", "DEBRIEF") or role == "director":
            if prem.get("player_goal"):
                lines.append(f"  goal: {prem['player_goal']}")
        for o in self.store.objectives(cur["id"]):
            site = o["site"] or {}
            where = site.get("desc") or ""
            if role == "director" or o["status"] in ("active", "done") or not o["prereq"]:
                lines.append(f"  {o['id']} [{o['status']}] {o['name']}" + (f" - {where}" if where else "") + (" (optional)" if o["optional"] else ""))
        if role == "director" and prem.get("beats") and cur["state"] == "ACTIVE":
            ok, why = self.beats_allowed()
            lines.append("  optional beats (only when eligible" + (f" - now NOT: {why}" if not ok else " - eligible now") + "): "
                         + "; ".join(f"{b.get('purpose')}: {b.get('idea')}" for b in prem["beats"])[:200])
        if role == "director":
            bad = [e for e in self.store.elements(cur["id"]) if e["build"] == "failed" or e["verify"] == "failed"]
            if bad:
                lines.append("  FAILED parts: " + "; ".join(f"{e['id']} {e['role']}: {e['why'][:60]}" for e in bad[:5]))
            lines.append("  The operation controller builds and checks everything itself - don't design or build it again; "
                         "answer players from this status.")
        else:
            lines.append("  Speak only from this status. 'marked on the map' only if a marker is verified: "
                         + ("yes" if self.markers_verified() else "NO"))
        return "\n".join(lines)

    def markers_verified(self, max_age_s=120) -> bool:
        cur = self.store.current_op()
        if not cur:
            return False
        names = [n for n, m in self.marker_names.items() if m.get("op") == cur["id"]]
        if not names:
            return False
        if any(time.time() - m.get("verified", 0) > max_age_s for m in self.marker_names.values() if m.get("op") == cur["id"]):
            self._verify_markers(names, cur["id"])
        return any(m.get("verified") and m.get("op") == cur["id"] for m in self.marker_names.values())

    def transport_landed(self) -> bool:
        st = self.ctx.get("state")
        if st is None:
            return False
        with st._lock:
            trs = list(getattr(st, "transports", {}).values())
        for tr in trs:
            note = str(tr.get("note", ""))
            if tr.get("stage") in ("at_pickup", "at_dropoff") and "NOT on the ground" not in note:
                return True
            if "on the ground" in note and "NOT" not in note:
                return True
        return False

    def beats_allowed(self) -> tuple[bool, str]:
        """Optional encounters (twist deck) only when they make sense: never while an operation is being prepared, never
        at HQ before the players left, never in a fight or while a ride is being sorted out."""
        cur = self.store.current_op()
        if cur and cur["state"] != "ACTIVE":
            return False, f"operation {cur['state'].lower()}"
        st = self.ctx.get("state")
        hq = self._hq()
        pls = [p for p in (st.players() if st is not None else []) if p.get("pos")]
        if hq and pls and all(math.dist(p["pos"][:2], hq[:2]) < float(self.c.get("beat_min_from_hq_m", 600)) for p in pls):
            return False, "players are still at HQ"
        pc = self.ctx.get("pacing")
        try:
            why = str(pc.state().get("why", "")) if pc is not None else ""
        except Exception:  # noqa: BLE001
            why = ""
        if "in contact" in why:
            return False, "players are fighting"
        if st is not None:
            with st._lock:
                trs = list(getattr(st, "transports", {}).values())
            if any(t.get("stage") in ("tasked", "enroute_pickup", "at_pickup") for t in trs):
                return False, "a ride is being picked up"
        return True, ""

    # ================================================================== events from the mission
    def on_event(self, etype, data):
        with self._lock:
            self.events.append({"type": etype, "data": data or {}, "t": time.time()})
            self.events = self.events[-200:]

    # ================================================================== the loop
    def start(self):
        threading.Thread(target=self.run, daemon=True, name="controller18").start()

    def stop(self):
        self._stop.set()

    def run(self):
        errors = {}
        while not self._stop.wait(float(self.c["tick_s"])):
            try:
                self.tick()
                errors.clear()
            except Exception as e:  # noqa: BLE001
                # V019b: a bug in one step must not loop forever in silence (V019: 2 min of the same TypeError every 2.5 s)
                import traceback  # noqa: PLC0415
                cur = self.store.current_op()
                k = (cur or {}).get("id", "") + ":" + (cur or {}).get("state", "")
                errors[k] = errors.get(k, 0) + 1
                where = traceback.extract_tb(e.__traceback__)[-1]
                self.log("warn", f"operation controller: {type(e).__name__}: {e} ({where.name} line {where.lineno})")
                if cur and errors[k] >= 3:
                    errors.pop(k, None)
                    self._fail(cur, f"internal error while {self._state_words(cur['state'])} ({type(e).__name__} in {where.name})")

    def tick(self):
        st = self.ctx.get("state")
        if st is not None and hasattr(st, "ready") and not st.ready():
            return
        now = time.time()
        if now - self._roster_t > float(self.c["roster_every_s"]):
            self._roster_t = now
            self.refresh_roster()
        cur = self.store.current_op()
        if not cur:
            q = [r for r in self.store.open_requests() if r["status"] == "QUEUED" and not r["operation_id"]]
            if q:
                r = q[0]
                oid = self.store.add_operation("", {"request": r["text"], "requested_by": r["who"], "source": r["source"]}, self.session,
                                               self.c["campaign_id"])
                self.store.set_request(r["id"], "WAITING_FOR_APPROVAL", oid)
            return
        step = getattr(self, f"_step_{cur['state'].lower()}", None)
        if step is not None:
            step(cur)

    # ------------------------------------------------------------------ DRAFT
    def _step_draft(self, op):
        c = op["contract"]
        prem = c.get("premise") or {}
        disc = self._discovery_payload(c)
        if not prem and c.get("premise_seed"):
            c["calls"] = int(c.get("calls", 0)) + 1
            prem = self._premise_call(P.REVISE_SYS, {"PREVIOUS": c["premise_seed"], "CHANGE_REQUEST": c.get("change", ""), **disc}) \
                or dict(c["premise_seed"])
        if not prem:
            if int(c.get("calls", 0)) >= int(self.c["max_setup_model_calls"]):
                return self._fail(op, "too many model calls while drafting")
            c["calls"] = int(c.get("calls", 0)) + 1
            prem = self._premise_call(P.PREMISE_SYS, {"REQUEST": c.get("request", ""), **disc})
            if not prem:
                return self._fail(op, "could not draft an idea (model call failed)")
        prem, probs = P.clean_premise(prem, [t["name"] for t in disc["TOWNS"]])
        if c.get("drop_mandatory"):
            prem["mandatory"] = [m for m in prem["mandatory"] if m not in c["drop_mandatory"]]
        if not prem.get("area"):
            return self._fail(op, "no usable area near HQ")
        c["premise"], c["discovery"] = prem, {"factions": disc["FACTIONS"], "players": disc["PLAYERS"], "assets": disc["ASSETS"]}
        c["policy"] = self._faction_policy(prem, disc)
        if probs:
            c["premise_notes"] = probs
        self.store.update_op(op["id"], contract=c, name=prem["title"])
        if op.get("approved_by") or not self.c["confirm_premise"]:
            self._transition(op["id"], "PLANNING", f"approved ({op.get('approved_by') or 'auto'})")
            return
        self._transition(op["id"], "AWAITING_ADMIN", "premise drafted")
        warn = f" Note: {c['policy']['note']}" if c["policy"].get("note") else ""
        self.out.say(f"Op idea - {P.summary(prem)}{warn} Say 'go' to build it, or tell me what to change."[:380], "zeus", "all",
                     operation_id=op["id"])
        self._reminded[op["id"]] = time.time()

    # ------------------------------------------------------------------ AWAITING_ADMIN
    def _step_awaiting_admin(self, op):
        now = time.time()
        last = self._reminded.get(op["id"], op["updated"])
        if now - op["updated"] > float(self.c["approval_expire_s"]):
            self.cancel(op["id"], "system", "no admin answer")
            return
        if now - last > float(self.c["approval_reminder_s"]) and not op["contract"].get("reminded"):
            op["contract"]["reminded"] = True
            self.store.update_op(op["id"], contract=op["contract"])
            self.out.say(f"Still waiting on the op idea ({op['name']}) - 'go' to build it, or tell me what to change.", "zeus", "all",
                         operation_id=op["id"])
            self._reminded[op["id"]] = now

    # ------------------------------------------------------------------ PLANNING (designer + binding)
    def _step_planning(self, op):
        c = op["contract"]
        prem = c.get("premise") or {}
        tools = self.ctx["tools"]
        plan = c.get("plan_raw")
        if not plan:
            if int(c.get("calls", 0)) >= int(self.c["max_setup_model_calls"]) + 2:
                return self._fail(op, "too many model calls while planning")
            c["calls"] = int(c.get("calls", 0)) + 1
            self.calls += 1
            plan, warns = tools.plan_operation(self._designer_args(prem))
            if not plan:
                return self._fail(op, f"the designer failed: {warns}")
            c["plan_raw"], c["plan_warnings"] = plan, warns
        found = self._landmarks(plan.get("area_pos") or self._area_pos(prem))
        bound, problems = self.bind(plan, prem, found)
        if problems.get("mandatory"):
            if not c.get("rebind_tried"):
                c["rebind_tried"] = True
                c["plan_raw"] = None
                c["premise"]["mandatory_missing"] = problems["mandatory"]
                self.store.update_op(op["id"], contract=c)
                self.log("op", f"{op['id']}: mandatory landmark missing ({problems['mandatory']}) - replanning once")
                return
            return self._fail(op, "the story needs " + ", ".join(problems["mandatory"]) + " and there is none near the area")
        c["plan"] = bound
        c["binding_notes"] = problems.get("notes", [])
        self.store.update_op(op["id"], contract=c, plan=bound)
        self._store_graph(op["id"], bound, prem)
        runner = self.ctx.get("phases")
        if runner is not None:
            runner.load(bound)
            runner.controlled = True
        mem = self.ctx.get("memory")
        if mem is not None:
            mem.start_operation(bound.get("name") or prem.get("title"), prem.get("area"), float(prem.get("minutes") or 0),
                                bound.get("story") or prem.get("premise"))
            mem.operation["area_pos"] = bound.get("area_pos")
        rec = self.ctx.get("oprecord")
        if rec is not None:
            rec.start(bound, prem.get("area", ""), bound.get("area_pos"))
        fac = self.ctx.get("factions")
        if fac is not None:
            for side, w in (c.get("policy") or {}).get("apply", {}).items():
                r = fac.apply(side, w)
                self.store.add_fact(op["id"], f"faction:{side}", "uses", r[:160], "observed" if not r.startswith(("NOT_FOUND", "FAILED")) else "claim")
                if r.startswith(("NOT_FOUND", "FAILED")):
                    self.out.say(f"Faction note: {r[:200]}", "zeus", "all", operation_id=op["id"])
        self._transition(op["id"], "BUILDING", f"{len(self.store.elements(op['id']))} parts planned")

    def bind(self, plan: dict, prem: dict, found: list) -> tuple[dict, dict]:
        """Physical claims follow the map. -> (bound plan, {"mandatory": [...missing], "notes": [...]})"""
        notes, missing = [], []
        mandatory = set(prem.get("mandatory") or [])
        used_words = set()
        bmax = float(self.c["bind_max_m"])
        for ph in plan.get("phases") or []:
            for e in ph.get("elements") or []:
                if e.get("type") in SKIP_BUILD or not e.get("pos"):
                    continue
                words = B.landmark_words(B.element_text(e))
                for w in words:
                    f = B.nearest_landmark(found, B.kinds_for(w), e["pos"], bmax)
                    if f:
                        e["pos"] = list(f[1][:2])
                        e["bound"] = {"landmark": w, "kind": f[0], "class": f[2], "pos": list(f[1][:2]), "id": f[4] if len(f) > 4 else ""}
                        if e.get("type") in ("hostage", "stronghold"):
                            e["building"] = f[0] if f[0] in ("church", "mosque") else (e.get("building") or "house")
                        used_words.add(w)
                        notes.append(f"{e.get('type')} bound to the real {B.KIND_WORD.get(f[0], f[0])} at {f[1][:2]}")
                    else:
                        if w in mandatory:
                            missing.append(w)
                        for k in ("name", "description", "building", "building_type", "want", "intent", "what", "text"):
                            if e.get(k):
                                e[k] = B.strip_landmark(e[k], w, "the house" if k in ("building", "building_type") else "a building")
                        if e.get("building") in ("church", "mosque", "school", "hospital"):
                            e["building"] = "house"
                        notes.append(f"no {w} near {e.get('type')} - described as a building instead")
        for w in mandatory:
            if w not in used_words and w not in missing:
                f = B.nearest_landmark(found, B.kinds_for(w), plan.get("area_pos") or [0, 0], float(self.c["landmark_radius_m"]))
                if not f:
                    missing.append(w)
        # text the players will hear: drop landmark words that were not bound, drop unbound meetable people
        known = {c["name"] for c in prem.get("characters") or []} | {str(e.get(k)) for ph in plan.get("phases") or []
                                                                     for e in ph.get("elements") or [] for k in ("name", "informant_name") if e.get(k)}
        places = set(self._place_names())
        for k in ("briefing", "story", "concept"):
            if not plan.get(k):
                continue
            txt = str(plan[k])
            for w in B.landmark_words(txt):
                if w not in used_words:
                    txt = B.strip_landmark(txt, w, "a building")
            ghosts = B.unbound_meetable(txt, known, places)
            if ghosts:
                txt = B.drop_sentences_with(txt, ghosts)
                notes.append(f"{k}: removed people who don't exist ({', '.join(ghosts)})")
            plan[k] = txt
        # every premise character becomes a real, uniquely named person in the plan
        self._bind_characters(plan, prem, notes)
        return plan, {"mandatory": sorted(set(missing)), "notes": notes}

    def _bind_characters(self, plan, prem, notes):
        phases = plan.get("phases") or []
        if not phases:
            return
        names_in_plan = {}
        for ph in phases:
            for e in ph.get("elements") or []:
                for k in ("name", "informant_name"):
                    if e.get(k) and e.get("type") in ("hostage", "civilians"):
                        names_in_plan[str(e[k]).lower()] = e
        for ch in prem.get("characters") or []:
            nm = ch["name"]
            if nm.lower() in names_in_plan:
                continue
            target = None
            role = ch.get("role", "informant")
            if role == "hostage":
                target = next((e for ph in phases for e in ph.get("elements") or [] if e.get("type") == "hostage" and not e.get("_named")), None)
                if target is not None:
                    target["name"], target["_named"] = nm, True
                    notes.append(f"hostage named {nm}")
                    continue
            if role in ("informant", "witness"):
                target = next((e for ph in phases for e in ph.get("elements") or []
                               if e.get("type") == "civilians" and not e.get("informant_name")), None)
                if target is not None:
                    target["informant_name"] = nm
                    target["informant_persona"] = target.get("informant_persona") or ch.get("where_hint") or role
                    notes.append(f"informant {nm} assigned to a civilian group")
                    continue
                pos = plan.get("area_pos") or [0, 0]
                phases[0].setdefault("elements", []).append(
                    {"type": "civilians", "count": 1, "pos": list(pos[:2]), "informant_name": nm,
                     "informant_persona": ch.get("where_hint") or role,
                     "informant_knowledge": f"knows where the enemy is in {prem.get('area', 'the area')}", "_added": True})
                notes.append(f"{role} {nm} added as a real person in {prem.get('area')}")
            else:
                notes.append(f"{nm} ({role}) is background only - not meetable")

    def _store_graph(self, oid, plan, prem):
        """Objectives with prerequisites and typed predicates; elements with roles and required flags."""
        phases = plan.get("phases") or []
        plan_objs = [e for ph in phases for e in ph.get("elements") or [] if e.get("type") == "objective"]
        hostages = [e for ph in phases for e in ph.get("elements") or [] if e.get("type") == "hostage"]
        hq = self._hq()
        for i, o in enumerate(prem.get("objectives") or []):
            po = plan_objs[i] if i < len(plan_objs) else None
            pos = (po or {}).get("pos") or (hostages[0]["pos"] if hostages and o["kind"] in ("rescue", "extract") else plan.get("area_pos"))
            bound = (po or {}).get("bound") or next((h.get("bound") for h in hostages if o["kind"] == "rescue"), None)
            desc = B.describe_found([bound["kind"], bound["pos"]]) if bound else f"in {prem.get('area')}"
            succ, fail, fb = self._predicates(o, po, hostages, hq, pos)
            self.store.put_objective(oid, {"id": o["id"], "name": o["intent"], "prereq": o.get("prereq") or [],
                                           "site": {"pos": list(pos[:2]) if pos else None, "desc": desc, "plan_objective": (po or {}).get("id")},
                                           "status": "pending", "success": succ, "failure": fail, "fallbacks": fb,
                                           "optional": o.get("optional", False), "info": {"kind": o["kind"]}})
        from zeus12.ops import set_for  # noqa: PLC0415
        for pi, ph in enumerate(phases):
            start = ph.get("trigger", "start") == "start" or pi == 0
            els = list(ph.get("elements") or [])
            # content check at PLAN level (V012 did it per deploy, untracked): an empty objective gets a tracked set
            for o in [e for e in els if e.get("type") == "objective" and e.get("pos")]:
                r = float(o.get("radius") or 150) + 100
                if not any(e is not o and e.get("pos") and math.dist(e["pos"][:2], o["pos"][:2]) <= r and
                           e.get("type") in ("force", "stronghold", "hostage", "intel", "set", "civilians", "composition") for e in els):
                    els.append({"type": "set", "set": set_for(f"{o.get('name')} {o.get('description', '')}") or "observation_post",
                                "pos": list(o["pos"][:2]), "side": "east", "description": f"at objective {o.get('name')}", "_added": True})
            for ei, e in enumerate(els):
                ty = e.get("type", "")
                req = bool((ty in CRITICAL_TYPES or (ty == "set" and e.get("_added"))) and not (ty == "civilians" and not e.get("informant_name")))
                spec = dict(e)
                spec["_phase"], spec["_phase_start"], spec["_trigger"] = ph.get("name") or f"phase {pi + 1}", start, ph.get("trigger", "start")
                if ph.get("trigger_pos"):
                    spec["_trigger_pos"], spec["_trigger_radius"] = ph["trigger_pos"], ph.get("trigger_radius", 300)
                if ty == "twist":                       # optional beats wait for ACTIVE + eligibility, never at setup
                    build, req = "deferred", False
                elif ty in SKIP_BUILD and start:
                    build = "skip"
                else:
                    build = "planned" if start else "deferred"
                self.store.put_element(oid, {"id": f"E{pi + 1}.{ei + 1}", "role": ty, "spec": spec, "build": build, "required": req})

    def _predicates(self, o, po, hostages, hq, pos):
        kind = o["kind"]
        fail, fb = {}, []
        if kind == "rescue":
            name = (hostages[0].get("name") if hostages else "") or ""
            succ = {"type": "hostage_rescued", "name": name}
            fail = {"type": "hostage_died", "name": name}
        elif kind == "extract":
            name = (hostages[0].get("name") if hostages else "") or ""
            # the SAME living hostage must reach HQ (not just the players, not another vehicle)
            succ = {"type": "entity_near", "role": "hostage", "pos": list(hq[:2]) if hq else pos, "r": 200, "after": "hostage_rescued"}
            fail = {"type": "hostage_died", "name": name}
        elif kind in ("clear", "destroy") and po:
            succ = {"type": "objective_captured", "id": po.get("id")}
        elif kind == "intel":
            succ = {"type": "intel_found"}
            fb = ["fallback_intel"]
        else:
            succ = {"type": "players_near", "pos": list(pos[:2]) if pos else None, "r": float((po or {}).get("radius") or 150)}
        return succ, fail, fb

    # ------------------------------------------------------------------ BUILDING
    def _step_building(self, op):
        els = self.store.elements(op["id"])
        todo = [e for e in els if e["build"] in ("planned", "sent")]
        todo.sort(key=lambda e: (not e["required"], e["id"]))
        if not todo:
            self._transition(op["id"], "VERIFYING", "start parts built")
            return
        self.build_element(op, todo[0])

    def build_element(self, op, el) -> str:
        """One idempotent job. Returns its status."""
        oid = op["id"]
        idem = f"{oid}:r{op['revision']}:{el['id']}:v{1 + int(el['spec'].get('_repairs', 0))}"
        job = self.store.add_job(oid, el["id"], idem, el["role"], el["spec"])
        if job["status"] in ("done", "reconciled"):
            self.store.update_element(oid, el["id"], build="built", keys=job["result_keys"])
            return job["status"]
        pos = el["spec"].get("pos")
        if job["status"] == "sent" and job["seq_before"] is not None and pos:
            keys = self._keys_since(job["seq_before"], pos)
            if keys:
                self.store.update_job(idem, status="reconciled", result_keys=keys, receipt="found in the game after an unclear answer")
                self.store.update_element(oid, el["id"], build="built", keys=keys, why="reconciled after a timeout")
                self.log("op", f"{oid} {el['id']}: reconciled {keys} (no second spawn)")
                return "reconciled"
        if int(job["attempt"]) >= int(self.c["max_job_attempts"]):
            self.store.update_job(idem, status="failed")
            self.store.update_element(oid, el["id"], build="failed", why=(job["receipt"] or "no answer")[:160])
            return "failed"
        seq = self._key_seq()
        self.store.update_job(idem, status="sent", attempt=int(job["attempt"]) + 1, seq_before=seq)
        self.store.update_element(oid, el["id"], build="sent")
        out = self._deploy_one(el)
        if AMBIGUOUS.search(out):
            self.store.update_job(idem, receipt=out[:200])
            self.log("warn", f"{oid} {el['id']}: unclear answer ({out[:60]}) - will reconcile before any retry")
            return "sent"
        if out.startswith("REFUSED: identical"):
            # the duplicate guard saw the very same call succeed moments ago: that IS this job's result, never a failure
            prev = [j for j in self.store.jobs(oid) if j["element_id"] == el["id"] and j["status"] in ("done", "reconciled") and j["result_keys"]]
            keys = prev[-1]["result_keys"] if prev else ([str(el["spec"]["id"])] if el["role"] == "objective" and el["spec"].get("id") else [])
            self.store.update_job(idem, status="done", result_keys=keys, receipt="same call already done (duplicate guard)")
            self.store.update_element(oid, el["id"], build="built", keys=keys, why="")
            return "done"
        if out.startswith(BAD):
            self.store.update_job(idem, status="planned" if int(job["attempt"]) + 1 < int(self.c["max_job_attempts"]) else "failed",
                                  receipt=out[:200])
            self.store.update_element(oid, el["id"], build="planned" if int(job["attempt"]) + 1 < int(self.c["max_job_attempts"]) else "failed",
                                      why=out[:160])
            return "failed"
        keys = list(dict.fromkeys(KEY_RX.findall(out)))
        if el["role"] == "objective" and el["spec"].get("id"):
            keys = [str(el["spec"]["id"])] + keys
        self.store.update_job(idem, status="done", result_keys=keys, receipt=out[:200])
        self.store.update_element(oid, el["id"], build="built", keys=keys, why="")
        for k in keys[:6]:
            self.store.add_fact(oid, k, "element", el["id"], "observed", f"job {idem}")
        return "done"

    def _deploy_one(self, el) -> str:
        """Through the existing, tested element code (PhaseRunner14.deploy for one element)."""
        runner = self.ctx.get("phases")
        spec = {k: v for k, v in el["spec"].items() if not k.startswith("_")}
        if runner is None:
            return "FAILED: no phase runner"
        ph = {"name": el["spec"].get("_phase", "phase"), "trigger": el["spec"].get("_trigger", "start"), "elements": [spec], "deployed": True}
        saved, saved_cc = runner.on_phase, getattr(runner, "content_check", None)
        runner.on_phase = None
        runner.content_check = lambda _ph: []          # done at plan level, as tracked elements
        try:
            res = runner.deploy(ph) or []
        except Exception as e:  # noqa: BLE001
            return f"FAILED: {type(e).__name__}: {e}"
        finally:
            runner.on_phase = saved
            if saved_cc is not None:
                runner.content_check = saved_cc
            else:
                del runner.content_check
        txt = " | ".join(str(r) for r in res)
        ty, _, body = txt.partition(": ")
        return body or txt or "FAILED: nothing done"

    # ------------------------------------------------------------------ VERIFYING
    def _step_verifying(self, op):
        oid = op["id"]
        els = [e for e in self.store.elements(oid) if e["spec"].get("_phase_start") and e["build"] not in ("skip", "deferred")]
        crit = [e for e in els if e["required"]]
        problems = []
        for e in crit:
            ok, why = self.verify_element(oid, e)
            self.store.update_element(oid, e["id"], verify="verified" if ok else "failed", why="" if ok else why)
            if not ok:
                problems.append((e, why))
        if problems:
            repairable = [(e, w) for e, w in problems if int(e["spec"].get("_repairs", 0)) < 1]
            if repairable:
                for e, w in repairable:
                    spec = dict(e["spec"])
                    spec["_repairs"] = int(spec.get("_repairs", 0)) + 1
                    self.store.update_element(oid, e["id"], spec=spec, build="planned", verify="unverified", why=f"repair: {w[:100]}")
                self._transition(oid, "BUILDING", "repairing: " + "; ".join(f"{e['id']} {w[:50]}" for e, w in repairable))
                return
            return self._fail(op, "key parts could not be built/checked: " + "; ".join(f"{e['role']} ({w[:60]})" for e, w in problems))
        self._draw_markers(op)
        self._inspect_main_scene(op)
        self._transition(oid, "READY", "all key parts verified")

    def verify_element(self, oid, e) -> tuple[bool, str]:
        role, keys, spec = e["role"], e["keys"], e["spec"]
        if e["build"] == "failed":
            return False, e["why"] or "not built"
        if role == "objective":
            st = self.ctx.get("state")
            if st is not None and hasattr(st, "_obj_t"):
                st._obj_t = 0                            # the objective list is cached 5 s - ask the game now
            objs = {str(o.get("id", "")).upper(): o for o in (st.objectives() if st is not None else [])}
            o = objs.get(str(spec.get("id", "")).upper())
            if not o:
                return False, f"objective {spec.get('id')} is not in the game"
            if spec.get("pos") and o.get("pos") and math.dist(o["pos"][:2], spec["pos"][:2]) > 250:
                return False, "objective is far from its bound place"
            return True, ""
        if role == "composition":
            g = self.ctx.get("ground")
            ck = [k for k in keys if k.startswith("C")]
            if ck and (g is None or ck[0] in g.scenes):
                return True, ""
            return (False, "scene not registered") if not ck else (True, "")
        ents = self._entities([k for k in keys if k[0] in "PVNK"])
        if role == "hostage":
            n = [x for x in ents if str(x.get("key", "")).startswith("N") and x.get("exists") and x.get("alive")]
            if not n:
                return False, "hostage not found alive in the game"
            want = str(spec.get("name") or "")
            if want and not any(want.lower() in str(x.get("name", "")).lower() for x in n):
                tools = self.ctx["tools"]
                tools.run("brief_npc", {"npc": n[0]["key"], "name": want, "role": "hostage", "persona": spec.get("persona") or "hostage",
                                        "knowledge": spec.get("knowledge") or "who took them"}, "controller18")
                again = self._entities([n[0]["key"]])
                if not any(want.lower() in str(x.get("name", "")).lower() for x in again):
                    # the rename did not take: the story follows the game (one person, his real name) - never a second spawn
                    real = str(again[0].get("name") if again else n[0].get("name"))
                    self._adopt_name(oid, e, want, real)
            return True, ""
        if role == "civilians":
            want = str(spec.get("informant_name") or "")
            st = self.ctx.get("state")
            npcs = dict(getattr(st, "npcs", {}) or {}) if st is not None else {}
            if want and not any(want.lower() in str(v.get("name", "")).lower() for v in npcs.values()):
                reg = self.ctx.get("registry")
                hit = reg.lookup(want) if reg is not None and hasattr(reg, "lookup") else []
                if not hit:
                    return False, f"{want} was not created"
            return True, ""
        if role in ("stronghold", "intel"):
            alive = [x for x in ents if x.get("exists")]
            return (True, "") if alive or not keys else (False, f"{role} not found in the game")
        return True, ""

    def _adopt_name(self, oid, e, old, new):
        spec = dict(e["spec"])
        spec["name"] = new
        self.store.update_element(oid, e["id"], spec=spec, why=f"in-game name {new} (story said {old})")
        for o in self.store.objectives(oid):
            changed = False
            for k in ("success", "failure"):
                if (o[k] or {}).get("name") == old:
                    o[k]["name"] = new
                    changed = True
            if changed:
                self.store.put_objective(oid, o)
        op = self.store.op(oid)
        c = op["contract"]
        for ch in (c.get("premise") or {}).get("characters") or []:
            if ch.get("name") == old:
                ch["name"] = new
        self.store.update_op(oid, contract=c)
        self.store.add_fact(oid, e["keys"][0] if e["keys"] else e["id"], "name", new, "observed", f"rename to {old} failed")
        self.log("op", f"{oid}: {old} is called {new} in the game - the briefing uses {new}")

    # ------------------------------------------------------------------ READY / ACTIVE
    def _step_ready(self, op):
        c = op["contract"]
        if not c.get("briefed"):
            for line in self.briefing(op):
                self.out.say(line, "hq", "all", operation_id=op["id"], assertions=["verified_bindings"])
            c["briefed"] = time.time()
            self.store.update_op(op["id"], contract=c)
            if not self.c["auto_launch"]:
                self.out.say(f"{op['name']} is ready. Admin: say 'go' to launch.", "zeus", "all", operation_id=op["id"])
        if self.c["auto_launch"]:
            self._go_active(op, "auto")

    def _go_active(self, op, who):
        self._transition(op["id"], "ACTIVE", f"launched by {who}")
        for r in self._requests_of(op["id"]):
            self.store.set_request(r["id"], "SUCCEEDED", note="operation ready and running")
        for o in self.store.objectives(op["id"]):
            if not o["prereq"]:
                self.store.set_objective(op["id"], o["id"], "active")
        self._insertion(op)

    def _step_active(self, op):
        oid = op["id"]
        # deferred phases: build ahead of the players when their trigger fires
        act = next((t["t"] for t in self.store.transitions(oid) if t["to_state"] == "ACTIVE"), time.time())
        for e in self.store.elements(oid):
            if e["build"] != "deferred":
                continue
            if e["role"] == "twist":
                due = self._trigger_due(op, dict(e["spec"], _trigger="start" if e["spec"].get("_phase_start") else e["spec"].get("_trigger")))
                if due and self.beats_allowed()[0]:
                    self.store.update_element(oid, e["id"], build="planned")
                elif time.time() - act > float(self.c.get("beat_expire_min", 25)) * 60:
                    self.store.update_element(oid, e["id"], build="expired", why="never eligible - dropped quietly")
                continue
            if self._trigger_due(op, e["spec"]):
                self.store.update_element(oid, e["id"], build="planned")
        todo = [e for e in self.store.elements(oid) if e["build"] in ("planned", "sent")]
        if todo:
            self.build_element(op, sorted(todo, key=lambda e: (not e["required"], e["id"]))[0])
        self.evaluate_objectives(op)

    def _trigger_due(self, op, spec) -> bool:
        trig = str(spec.get("_trigger") or "start")
        kind, _, arg = trig.partition(":")
        st = self.ctx.get("state")
        if kind == "after_minutes":
            act = next((t["t"] for t in self.store.transitions(op["id"]) if t["to_state"] == "ACTIVE"), time.time())
            return time.time() - act >= float(arg or 5) * 60
        if kind == "players_near" and spec.get("_trigger_pos") and st is not None:
            return any(math.dist(p["pos"][:2], spec["_trigger_pos"][:2]) < float(spec.get("_trigger_radius", 300))
                       for p in st.players() if p.get("pos"))
        if kind == "after_objective":
            for o in self.store.objectives(op["id"]):
                if (o["site"] or {}).get("plan_objective", "").upper() == arg.strip().upper() or o["id"] == arg.strip().upper():
                    return o["status"] == "done"
            objs = {str(o.get("id", "")).upper(): o for o in (st.objectives() if st is not None else [])}
            return (objs.get(arg.strip().upper()) or {}).get("state") == "captured"
        return kind == "start"

    def evaluate_objectives(self, op):
        oid = op["id"]
        objs = self.store.objectives(oid)
        done = {o["id"] for o in objs if o["status"] == "done"}
        for o in objs:
            if o["status"] in ("done", "failed"):
                continue
            if o["status"] == "pending" and all(p in done for p in o["prereq"]):
                self.store.set_objective(oid, o["id"], "active")
                o["status"] = "active"
            if self._pred(o["success"], op):
                self.store.set_objective(oid, o["id"], "done")
                done.add(o["id"])
                self.store.add_fact(oid, o["id"], "status", "done", "observed", json.dumps(o["success"])[:120])
                self.out.say(f"Good work - {o['name']}: done.", "hq", "all", operation_id=oid, assertions=[f"objective_done:{o['id']}"])
            elif o["failure"] and self._pred(o["failure"], op):
                if o["fallbacks"] and not (o["info"] or {}).get("fallback_used"):
                    self._activate_fallback(op, o)
                else:
                    self.store.set_objective(oid, o["id"], "failed")
                    self.out.say(f"Bad news - {o['name']} can't be completed any more.", "hq", "all", operation_id=oid)
        objs = self.store.objectives(oid)
        main = [o for o in objs if not o["optional"]]
        if main and all(o["status"] in ("done", "failed") for o in main):
            ok = all(o["status"] == "done" for o in main)
            self._debrief(op, "success" if ok else "failure")
        # an informant died: the clue moves to a fallback (documents) instead of a silent contradiction
        for ev in self._events("killed"):
            name = str(ev["data"].get("name") or "")
            for o in objs:
                if o["fallbacks"] and o["status"] in ("pending", "active") and not (o["info"] or {}).get("fallback_used"):
                    if any(name and name.lower() in str(e["spec"].get("informant_name", "")).lower() for e in self.store.elements(oid)):
                        self._activate_fallback(op, o)

    def _pred(self, p, op) -> bool:
        if not p:
            return False
        t = p.get("type")
        st = self.ctx.get("state")
        if p.get("after") and not self._events(p["after"]):
            return False
        if t in ("hostage_rescued", "hostage_died"):
            nm = str(p.get("name") or "").lower()
            return any((not nm) or nm in str(e["data"].get("name", "")).lower() for e in self._events(t))
        if t == "intel_found":
            return bool(self._events("intel_found"))
        if t == "objective_captured":
            objs = {str(o.get("id", "")).upper(): o for o in (st.objectives() if st is not None else [])}
            return (objs.get(str(p.get("id", "")).upper()) or {}).get("state") == "captured"
        if t == "entity_near" and p.get("pos"):
            keys = [k for e in self.store.elements(op["id"]) if e["role"] == p.get("role") for k in e["keys"] if k.startswith("N")]
            return any(x.get("exists") and x.get("alive") and x.get("pos") and math.dist(x["pos"][:2], p["pos"][:2]) <= float(p.get("r", 200))
                       for x in self._entities(keys))
        if t == "players_near" and p.get("pos") and st is not None:
            return any(math.dist(pl["pos"][:2], p["pos"][:2]) <= float(p.get("r", 150)) for pl in st.players() if pl.get("pos"))
        return False

    def _activate_fallback(self, op, o):
        info = dict(o["info"] or {})
        info["fallback_used"] = time.time()
        self.store._x("UPDATE objectives SET info=? WHERE operation_id=? AND id=?", (json.dumps(info), op["id"], o["id"]))
        pos = (o["site"] or {}).get("pos") or (op["plan"] or {}).get("area_pos")
        if not pos:
            return
        eid = f"F.{o['id']}"
        self.store.put_element(op["id"], {"id": eid, "objective_id": o["id"], "role": "intel", "required": True, "build": "planned",
                                          "spec": {"type": "intel", "pos": list(pos[:2]), "item": "documents", "title": "documents",
                                                   "text": f"Notes about {o['name']}", "_phase": "fallback", "_phase_start": False}})
        o["success"] = {"type": "intel_found"}
        self.store.put_objective(op["id"], {**o, "info": info})
        self.store.add_fact(op["id"], o["id"], "fallback", "documents placed", "planned")
        self.out.say("Change of plan: our contact is gone, but he kept notes - search the area for documents.", "hq", "all",
                     operation_id=op["id"])

    def _debrief(self, op, result):
        oid = op["id"]
        objs = self.store.objectives(oid)
        jr = self.ctx.get("journal")
        kills = ""
        try:
            kills = jr.render(3600, 3) if jr is not None else ""
        except Exception:  # noqa: BLE001
            kills = ""
        summary = (f"{op['name']}: {result}. " + "; ".join(f"{o['id']} {o['name']} {o['status']}" for o in objs))[:500]
        self._transition(oid, "DEBRIEF", result)
        self.out.say(f"Debrief - {op['name']}: " + ("mission accomplished. " if result == "success" else "it didn't all go to plan. ")
                     + "; ".join(f"{o['name']} {o['status']}" for o in objs)[:250], "hq", "all", operation_id=oid)
        fates = {e["spec"].get("name") or e["spec"].get("informant_name"): e["verify"] for e in self.store.elements(oid)
                 if e["spec"].get("name") or e["spec"].get("informant_name")}
        self.store.add_outcome(oid, self.c["campaign_id"], op["name"], result, summary + (f" Combat: {kills[:200]}" if kills else ""), fates)
        mem = self.ctx.get("memory")
        if mem is not None and getattr(mem, "operation", None):
            try:
                mem.end_operation(result)
            except Exception:  # noqa: BLE001
                pass
        runner = self.ctx.get("phases")
        if runner is not None and getattr(runner, "controlled", False):
            runner.clear()
            runner.controlled = False
        self._transition(oid, "ARCHIVED", "debriefed")

    def _step_debrief(self, op):
        self._transition(op["id"], "ARCHIVED", "debriefed")

    def _step_repairing(self, op):
        self._transition(op["id"], "BUILDING", "repair jobs queued")

    # ------------------------------------------------------------------ insertion / logistics
    def _insertion(self, op):
        prem = (op["contract"] or {}).get("premise") or {}
        mode = prem.get("insertion", "ground")
        plan = op["plan"] or {}
        area = plan.get("area_pos")
        hq = self._hq()
        st = self.ctx.get("state")
        pls = [p for p in (st.players() if st is not None else []) if p.get("pos")]
        if mode == "heli" and area and pls:
            if hq and math.dist(hq[:2], area[:2]) < 1200:
                self.out.say("The target is close - you go in on foot or by car from HQ.", "hq", "all", operation_id=op["id"])
                return
            idem = f"{op['id']}:r{op['revision']}:insertion:v1"
            job = self.store.add_job(op["id"], "insertion", idem, "transport", {})
            if job["status"] in ("done", "sent", "reconciled"):
                return
            self.store.update_job(idem, status="sent", attempt=1)
            out = self.ctx["tools"].run("transport", {"pickup": f"player:{pls[0]['name']}", "dropoff": f"[{round(area[0])}, {round(area[1])}]",
                                                      "vehicle": "nearest_helicopter", "passengers": [p["name"] for p in pls],
                                                      "reason": f"insertion for {op['name']}"}, "controller18")
            if str(out).startswith("FAILED") and "no helicopter" in str(out):
                out = self.ctx["tools"].run("transport", {"pickup": f"player:{pls[0]['name']}", "dropoff": f"[{round(area[0])}, {round(area[1])}]",
                                                          "vehicle": "spawn_helicopter", "passengers": [p["name"] for p in pls],
                                                          "reason": f"insertion for {op['name']}"}, "controller18")
            self.store.update_job(idem, status="done" if not str(out).startswith(BAD) else "failed", receipt=str(out)[:200],
                                  result_keys=KEY_RX.findall(str(out)))
            if str(out).startswith(BAD):
                self.out.say(f"No helicopter for the insertion ({str(out)[:80]}) - take a vehicle from HQ.", "hq", "all", operation_id=op["id"])
        elif mode == "ground":
            self.out.say("Insertion by road - take a vehicle from HQ.", "hq", "all", operation_id=op["id"])

    # ------------------------------------------------------------------ markers (must kinds, verified)
    def _draw_markers(self, op):
        md = self.ctx.get("mapdraw")
        if md is None:
            return
        from zeus11.mapdraw import _sqf, layout  # noqa: PLC0415
        items = []
        for o in self.store.objectives(op["id"]):
            pos = (o["site"] or {}).get("pos")
            if pos and not o["prereq"] and not o["optional"]:
                items.append({"kind": "objective", "pos": pos, "text": o["name"][:20] or "Objective"})
        if not items:
            return
        owner = "op18"
        existing = [m["pos"] for n, m in md.markers.items() if not n.startswith(f"aiz11_{owner}_")]
        specs, notes = layout(items, False, owner, 1, 6, 80.0, existing)
        if not specs:
            self.store.add_fact(op["id"], "markers", "drawn", "none: " + "; ".join(notes[:2]), "observed")
            return
        r = self.ctx["tools"].bridge.query(f"[{_sqf([s['spec'] for s in specs])}] call AIZ11_fnc_mapDraw", timeout=6)
        with md._lock:
            for s in specs:
                md.markers[s["name"]] = {"owner": owner, "kind": s["kind"], "pos": s["pos"], "follow": None, "t": time.time()}
        for s in specs:
            self.marker_names[s["name"]] = {"pos": s["pos"], "kind": s["kind"], "op": op["id"], "verified": 0}
        if isinstance(r, dict) and r.get("ok"):
            self._verify_markers([s["name"] for s in specs], op["id"])

    def _verify_markers(self, names, oid):
        r = self.ctx["tools"]._q(f"[{json.dumps(names)}] call AIZ18_fnc_markers", timeout=5)
        present = {m[0] for m in (r.get("markers") or [])} if isinstance(r, dict) else set()
        for n in names:
            if n in self.marker_names:
                self.marker_names[n]["verified"] = time.time() if n in present else 0
        self.store.add_fact(oid, "markers", "verified", sorted(present), "observed", "AIZ18_fnc_markers")

    def _inspect_main_scene(self, op):
        insp = self.ctx.get("inspector")
        if insp is None:
            return
        comps = [e for e in self.store.elements(op["id"]) if e["role"] == "composition" and e["build"] == "built" and e["required"]]
        for e in comps[:1]:
            ck = next((k for k in e["keys"] if k.startswith("C")), None)
            if not ck:
                continue
            res = insp.inspect([ck], "Is this scene standing properly: nothing floating, buried, or clipping into houses or each other?",
                               purpose="scene", pos=e["spec"].get("pos"))
            self.store.add_fact(op["id"], ck, "visual_check", res.get("result"), "visual", res.get("summary", "")[:200])
            if res.get("result") == "FAIL":
                self.store.update_element(op["id"], e["id"], why=f"camera: {res.get('summary', '')[:120]}")

    # ------------------------------------------------------------------ briefing from verified bindings
    def briefing(self, op) -> list[str]:
        prem = (op["contract"] or {}).get("premise") or {}
        plan = op["plan"] or {}
        ref_pos, ref_name = self._hq() or plan.get("area_pos"), "HQ"
        lines = [f"{op['name']}. {prem.get('premise') or plan.get('story', '')}".strip()[:360]]
        objs = [o for o in self.store.objectives(op["id"])]
        parts = []
        for o in objs:
            if o["prereq"]:
                continue
            pos = (o["site"] or {}).get("pos")
            where = (o["site"] or {}).get("desc") or ""
            if pos and ref_pos:
                where = f"{where}, {where_text(pos, ref_pos, ref_name)}".strip(", ")
            parts.append(f"{o['name']}" + (f" - {where}" if where else ""))
        if parts:
            lines.append(("First: " + "; then ".join(parts))[:360])
        chars = []
        for e in self.store.elements(op["id"]):
            nm = e["spec"].get("informant_name")
            if nm and e["verify"] == "verified":
                chars.append(f"Ask for {nm} in {prem.get('area')} - they know something useful")
        if chars:
            lines.append("; ".join(chars)[:300])
        if self.markers_verified():
            lines.append("Objective is marked on your map.")
        else:
            lines.append("No map marker - go by the directions above.")
        return lines

    # ================================================================== helpers
    def _transition(self, oid, state, why=""):
        self.store.set_state(oid, state, why)
        self.log("op", f"{oid} -> {state}" + (f" ({why[:100]})" if why else ""))

    def _fail(self, op, why):
        self._transition(op["id"], "FAILED", why)
        for r in self._requests_of(op["id"]):
            self.store.set_request(r["id"], "FAILED", note=why)
        runner = self.ctx.get("phases")
        if runner is not None and getattr(runner, "controlled", False):
            runner.clear()
            runner.controlled = False
        self.out.say(f"I couldn't set the operation up: {why[:200]}. Say 'retry', or tell me what to change.", "zeus", "all", operation_id=op["id"])

    def _requests_of(self, oid):
        return [r for r in self.store._all("SELECT * FROM requests WHERE operation_id=?", (oid,))]

    def _voice(self, channel):
        return "hq" if channel in ("side", "group", "command", "vehicle") else "zeus"

    @staticmethod
    def _state_words(st):
        return {"DRAFT": "being drafted", "AWAITING_ADMIN": "waiting for an admin", "PLANNING": "being planned", "BUILDING": "being built",
                "VERIFYING": "being checked", "REPAIRING": "being fixed", "READY": "ready", "ACTIVE": "running", "PAUSED": "paused",
                "DEBRIEF": "being debriefed"}.get(st, st.lower())

    def _hq(self):
        st = self.ctx.get("state")
        try:
            return st.ensure_base() if st is not None and hasattr(st, "ensure_base") else getattr(st, "base", None)
        except Exception:  # noqa: BLE001
            return getattr(st, "base", None)

    def _place_names(self):
        st = self.ctx.get("state")
        try:
            return [p.get("name") if isinstance(p, dict) else p[0] for p in (getattr(st, "places", None) or [])]
        except Exception:  # noqa: BLE001
            return []

    def _area_pos(self, prem):
        st = self.ctx.get("state")
        try:
            return list(st.resolve(prem.get("area"))[:2])
        except Exception:  # noqa: BLE001
            return self._hq()

    def _discovery_payload(self, contract) -> dict:
        st = self.ctx.get("state")
        hq = self._hq()
        towns = []
        if st is not None and hq:
            try:
                for d, n, ty, _p, b in st.places_near(hq, 12):
                    if d <= float(self.c["max_area_km"]) * 1000 and d > 300:
                        towns.append({"name": n, "type": ty, "distance_m": int(d)})
            except Exception:  # noqa: BLE001
                pass
        fac = self.ctx.get("factions")
        facs = []
        if fac is not None:
            try:
                facs = sorted({f"{x[2]} ({x[0]})" for x in fac.available()})[:16]
            except Exception:  # noqa: BLE001
                facs = []
        roster = [{"name": p["name"], "role": p["role"], "caps": p["caps"]} for p in self.store.players(connected_only=True)]
        if not roster and st is not None:
            roster = [{"name": p.get("name")} for p in st.players()]
        assets = []
        try:
            r = self.ctx["tools"]._q(f"['any', {json.dumps(list(hq[:2]))}, 300] call AIZ5_fnc_findVehicles", timeout=6) if hq else None
            assets = [f"{v.get('name')} ({v.get('vehicle')})" for v in (r.get("vehicles") or [])][:10] if isinstance(r, dict) else []
        except Exception:  # noqa: BLE001
            assets = []
        past = self.store.outcomes(self.c["campaign_id"], 3)
        hints = self.store.search_notes(str(contract.get("request", "")), "playbook", 2)
        return {"TOWNS": towns, "FACTIONS": facs, "PLAYERS": roster, "ASSETS": assets,
                "PAST_OPERATIONS": [f"{o['name']}: {o['result']}" for o in past], "GM_PLAYBOOKS": [f"{h['title']}: {h['body']}" for h in hints],
                "HQ": hq, "AREA_HINT": contract.get("area_hint", "")}

    def _faction_policy(self, prem, disc) -> dict:
        """Prefer RHS when loaded; honour explicit choices; say what is missing instead of silently using vanilla."""
        avail = " ".join(disc.get("FACTIONS") or []).lower()
        want = prem.get("factions") or {}
        apply, note = {}, ""
        for role, side in (("enemy", "east"), ("friendly", "west")):
            w = str(want.get(role) or "").strip()
            if not w or w.lower() in ("default", "vanilla", "none"):
                if "rhs" in avail and self.c.get("prefer_rhs", True):
                    w = "rhs russian" if side == "east" else "rhs us army"
                else:
                    continue
            if "rhs" in w.lower() and "rhs" not in avail:
                note = (note + f" {role} faction {w!r} is not loaded - vanilla will be used unless you change it.").strip()
                continue
            apply[side] = w
        return {"apply": apply, "note": note}

    def _designer_args(self, prem) -> dict:
        chars = "; ".join(f"{c['name']} ({c['role']})" for c in prem.get("characters") or [])
        objs = "; ".join(f"{o['id']} {o['kind']}: {o['intent']}" + (f" after {','.join(o['prereq'])}" if o["prereq"] else "") for o in prem["objectives"])
        missing = prem.get("mandatory_missing") or []
        brief = (f"{prem.get('premise')} Goal: {prem.get('player_goal')} Objectives: {objs}. "
                 + (f"Characters (use EXACTLY these names, one person each): {chars}. " if chars else "")
                 + (f"Must be at a real {', '.join(prem['mandatory'])}. " if prem.get("mandatory") and not missing else "")
                 + (f"There is NO {', '.join(missing)} near {prem.get('area')} - do not use one. " if missing else "")
                 + "Do not name any other person the players should meet.")
        return {"area": prem["area"], "brief": brief[:1200], "minutes": prem.get("minutes", 30), "difficulty": "normal"}

    def _premise_call(self, sysmsg, payload) -> dict:
        self.calls += 1
        try:
            p, usage = self.ctx["client"].json_call("role:designer", sysmsg, payload, 1200, temperature=0.8)
            tr = self.ctx.get("trace")
            if tr is not None:
                tr.record("premise", "operation_premise", [], 0, usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                          usage.get("model", "deepseek-flash"), cached=usage.get("cache_read_input_tokens", 0))
            return p if isinstance(p, dict) else {}
        except Exception as e:  # noqa: BLE001
            self.log("warn", f"premise call failed: {e}")
            return {}

    def _landmarks(self, pos) -> list:
        if not pos:
            return []
        r = self.ctx["tools"]._q(f"[{json.dumps([round(pos[0]), round(pos[1])])}, {int(self.c['landmark_radius_m'])}] call AIZ18_fnc_landmarks",
                                 spawn=True, timeout=20)
        return (r.get("found") or []) if isinstance(r, dict) else []

    def _key_seq(self):
        r = self.ctx["tools"]._q("call AIZ18_fnc_keySeq", timeout=4)
        try:
            return int(r) if not isinstance(r, dict) else None
        except (TypeError, ValueError):
            return None

    def _keys_since(self, seq, pos, radius=250) -> list:
        r = self.ctx["tools"]._q(f"[{int(seq)}, {json.dumps([round(pos[0]), round(pos[1])])}, {radius}] call AIZ18_fnc_keysSince", timeout=6)
        return list(r.get("keys") or []) if isinstance(r, dict) else []

    def _entities(self, keys) -> list:
        if not keys:
            return []
        r = self.ctx["tools"]._q(f"[{json.dumps(keys)}] call AIZ18_fnc_entities", timeout=6)
        return list(r.get("items") or []) if isinstance(r, dict) else []

    def _events(self, etype):
        with self._lock:
            return [e for e in self.events if e["type"] == etype]

    # ------------------------------------------------------------------ roster
    def refresh_roster(self):
        r = self.ctx["tools"]._q("call AIZ18_fnc_roster", timeout=5)
        if not isinstance(r, dict) or not isinstance(r.get("players"), list):
            return
        present = set()
        known = {p["uid"]: p for p in self.store.players()}
        for p in r["players"]:
            uid = str(p.get("uid") or p.get("name"))
            present.add(uid)
            caps = [k for k in ("pilot_slot", "medic", "engineer", "explosives") if p.get(k)]
            was = known.get(uid)
            self.store.upsert_player(uid, p.get("name", ""), self.session, p.get("side", ""), p.get("group", ""), p.get("role", ""),
                                     caps, p.get("vehicle", ""), True)
            if was and not was["connected"]:
                self.log("game", f"roster: {p.get('name')} reconnected (same player, uid kept)")
        self.store.mark_disconnected(present)
