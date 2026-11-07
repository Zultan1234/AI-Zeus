"""Task officers: a small ReAct loop per task - PLAN (where/how) -> ACT -> VERIFY -> FIX.

The Director (or Comms via ask_director) assigns a task. An officer thread:
  1. plans with spatial tools (find_site: LZs, staging areas out of sight, rally points),
  2. acts with the hand-written tools (transport, send_support, move_group, place_units...),
  3. writes success criteria (set_criteria) - code adds sensible defaults too,
then the Verifier measures it in the game. Not done in time / stuck / destroyed ->
the officer gets the measured report and tries something DIFFERENT (max attempts);
after that the task is escalated: Director decides, HQ tells the players the truth.
"""
from __future__ import annotations

import threading
import time

from .verifier import default_criteria

OFFICER_SYS = """You are a TASK OFFICER in a live Arma 3 session. You own exactly ONE task and you make it really
happen in the game. You do not talk to players (HQ does that from the task board) - you plan, act and
define how success is measured.

1. PLAN WHERE AND HOW FIRST. Never use a player's exact position or a town centre as a landing or
   unloading point. Use find_site:
   - helicopter pickup/drop-off: purpose "lz", near the players/destination, min_m 80-150, max_m 500,
     avoid_enemies_m 300-400 -> open flat ground, no buildings/trees, no enemies.
   - support or reinforcements that drive in: purpose "staging", near the destination, min_m 700,
     max_m 1500 -> on a road, out of the players' sight; they then DRIVE to the players.
   - meeting point / where to wait: "rally"; high ground: "overwatch".
   Then refer to sites as "site:S3" in other tools. V014: for scenes (checkpoint, camp, outpost, mortar pit...) use
   sites(near, purpose) and build_scene(want, at=site:X..) - hand-made scenes, fitted and checked.
   LOOK-UP BUDGET: at most 3 look-ups (find_class / find_site / sites / lookup) before your first world-changing action
   (V013: an officer spent every round on find_class and never acted). Unknown class? Use a composition or a plain word.
2. ACT with tools (several in one response is fine): transport, send_support, move_group, place_units ...
3. set_criteria: how code will verify the task is done (positions, landed, players aboard, stages).
   Code also adds the obvious checks for transports and support teams.
4. task_note: one line for HQ with the useful details players need ("Pickup LZ: open field 300 m NE of
   you, marked site S3", "Engineers in a repair truck coming from the east road").

If this is a RETRY you get the verifier's measured report: change something real (another LZ, another
staging road, another vehicle, a shorter route) - never repeat the identical action.

V007 - LESS IS MORE:
- Do ONLY this task. Never add extra forces, overwatch, assaults or support nobody asked for.
- Smallest thing that works first: a wounded player / damaged vehicle / player who wants cover ->
  nearby_help (a friendly soldier already near him walks over and helps). send_support (a truck from
  far away) ONLY if nearby_help answers NO_FRIENDLY_NEAR.
- At most 2 world-changing actions per attempt.
- Simple things are ONE general tool, not a task: an empty vehicle for players -> spawn_vehicle(crew none);
  refuel/repair/rearm -> set_properties; move a vehicle somewhere -> move_vehicle (it finds a fitting spot:
  in front of a player, a road, a helipad, an airstrip, parking, open ground, or where it was before).
- V011 - USE THE REAL TOOLS FOR SET PIECES (the V010 playtest failed because plain civilians and a plain laptop
  object were used): hostages -> hostage_situation (one call per hostage: blindfold, task, call-outs, hold-space
  to free, they board vehicles with the players); intel -> place_intel (hold-space to take it, reveals a marker);
  enemies in a building -> garrison_building. The objects/people you create must be the ones you describe:
  never write names or roles in a description that the game objects don't have.
- A SET-UP task (kind deploy) is verified when the situation EXISTS (group_alive min 1, the hostage alive); a CLEAR task
  when the enemy is gone (group_cleared - never group_alive min 0);
  HQ then says it is set up - never that it is cleared.
- Map: draw_map once per set-up with what the players should know (objective area, LZ, rally) - never exact
  enemy positions or numbers.
- Criteria stages: transport_stage = enroute_pickup | at_pickup | boarded | at_dropoff | complete;
  support_stage = enroute | arrived | working | done. Use the EXACT ids the tools returned
  (TR..., S..., H..., P..., V...). The code already checks "transport complete" / "support done" itself."""

OFFICER_TOOLS = ["find_site", "find_vehicles", "get_player_context",
                 "nearby_help", "transport", "send_support", "move_group", "place_units", "set_objective",
                 "spawn_vehicle", "spawn_units", "set_properties", "find_class",
                 "zeus_action", "use_skill", "set_criteria", "task_note", "hold",
                 # V011: the real set-piece tools + location helpers
                 "find_building", "garrison_building", "hostage_situation", "place_intel", "move_vehicle", "find_spot",
                 "teleport", "delete_object", "draw_map"]


class TaskOfficers:
    def __init__(self, ctx, cfg, log):
        self.ctx, self.cfg, self.log = ctx, cfg, log
        self.board = ctx["board"]
        self._threads: dict = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ assign
    def assign(self, kind, goal, players=None, location=None, deadline_min=None, requested_by="director", details=""):
        board = self.board
        dl = deadline_min or self.cfg.get("default_task_minutes", 10)
        t = board.create(kind, goal, requested_by, players, dl, self.cfg.get("task_attempts", 2), location, details)
        self.log("order", f"[{t['id']}] task assigned ({kind}): {goal}")
        self._start(t["id"], None)
        return t

    def cancel(self, tid, why=""):
        t = self.board.set_status(tid, "cancelled", public=f"cancelled{': ' + why if why else ''}")
        md = self.ctx.get("mapdraw")
        if md is not None and t:
            md.clear(str(tid).lower(), "task cancelled")      # V011
        return f"task {tid} cancelled" if t else f"no task {tid}"

    def _start(self, tid, report):
        th = threading.Thread(target=self._work, args=(tid, report), daemon=True, name=f"officer-{tid}")
        with self._lock:
            self._threads[tid] = th
        th.start()

    # ------------------------------------------------------------------ one attempt
    def user_prompt(self, t, report):
        world = self.ctx["state"]
        pls = world.players()
        lines = [f"TASK {t['id']} ({t['kind']}): {t['goal']}",
                 f"requested by {t['requested_by']}; players concerned: {', '.join(t['players']) or 'all'}",
                 f"location hint: {t.get('location') or '-'}; details: {t.get('details') or '-'}",
                 f"attempt {t['attempts']} of {t['max_attempts']}; deadline {t.get('deadline_min')} min"]
        for p in pls[:6]:
            lines.append(f"PLAYER {p.get('name')} @ {p.get('pos')} grid {p.get('grid')} {p.get('vehicle') or 'on foot'}")
        if world.base:
            lines.append(f"HQ (base) at {world.base}")
        center = pls[0]["pos"] if pls and pls[0].get("pos") else None
        if center:
            near = world.places_near(center, 5)
            if near:
                lines.append("PLACES: " + "; ".join(f"{n} {int(d)} m @{int(b)}" for d, n, _, _, b in near))
        with world._lock:
            sites = dict(world.sites)
        if sites:
            lines.append("KNOWN SITES: " + "; ".join(f"site:{k} {v['purpose']} {v['pos']} ({v.get('label', '')})" for k, v in list(sites.items())[-6:]))
        if report:
            lines.append(f"=== RETRY - the verifier measured: {report} ===")
            if t.get("history"):
                lines.append("TASK HISTORY: " + " | ".join(t["history"][-6:]))
        else:
            lines.append("=== Plan where/how, act, then set_criteria and task_note - in this response. ===")
        return "\n".join(lines)

    def _work(self, tid, report):
        board = self.board
        t = board.get(tid)
        if not t or t["status"] in ("done", "cancelled", "escalated", "failed"):
            return
        board.bump_attempt(tid)
        board.set_status(tid, "planned", public=("re-planning: " + report[:120]) if report else "being planned")
        t = board.get(tid)
        before = dict(t.get("refs") or {})
        self.log("director", f"[{tid}] officer attempt {t['attempts']}/{t['max_attempts']}" + (f" after: {report[:100]}" if report else ""))
        temp = self.cfg.get("temperatures", {}).get("officer")
        try:
            self.ctx["run_llm"](self.ctx, self.cfg, f"officer:{tid}", "role:officer",
                                OFFICER_SYS, self.user_prompt(t, report), OFFICER_TOOLS, 2,
                                self.cfg.get("officer_max_tokens", 3000), rounds=int(self.cfg.get("officer_rounds", 8)), must_act=True, temperature=temp)
        except Exception as e:
            self.log("warn", f"[{tid}] officer error: {e}")
        t = board.get(tid)
        if not t or t["status"] in ("cancelled",):
            return
        refs = t.get("refs") or {}
        new_refs = {k: v for k, v in refs.items() if before.get(k) != v}
        board.add_criteria(tid, default_criteria(t["kind"], new_refs or refs, t))
        t = board.get(tid)
        if t["criteria"]:
            board.set_status(tid, "active", public="under way")
            return
        # nothing measurable happened
        acted = bool(new_refs) or any("OK" in h or "placed" in h for h in t.get("history", [])[-4:])
        if acted:
            board.set_status(tid, "done", public="done (could not be measured)", note="no checkable result")
        else:
            self.problem(t, "the officer took no effective action", None)

    # ------------------------------------------------------------------ verifier callbacks
    def done(self, t, chk):
        snap = self.board.set_status(t["id"], "done", public="complete (verified)", note=chk.get("public"))
        self.log("game", f"[{t['id']}] VERIFIED DONE: {t['goal']}")
        hook = self.ctx.get("on_task_event")
        if hook and snap:
            hook(snap, "done", chk.get("public", ""))

    def problem(self, t, reason, chk):
        t = self.board.get(t["id"]) or t
        if t["status"] in ("done", "cancelled", "escalated", "failed"):
            return
        detail = reason + (f" | checks: {'; '.join(r['detail'] for r in chk['results'])}" if chk else "")
        self.log("warn", f"[{t['id']}] problem: {detail[:200]}")
        if t["attempts"] < t["max_attempts"]:
            self.board.log(t["id"], f"problem: {reason}")
            # pause verification while re-planning; extend the deadline a little for the new attempt
            self.board.set_status(t["id"], "planned", public=f"hit a problem ({reason[:80]}), re-planning")
            if t.get("deadline"):
                self.board.set_field(t["id"], "deadline", time.time() + float(t.get("deadline_min") or 10) * 60)
            self._start(t["id"], detail)
            hook = self.ctx.get("on_task_event")
            if hook:
                hook(self.board.get(t["id"]), "retry", reason)
            return
        snap = self.board.set_status(t["id"], "escalated", public=f"FAILED: {reason[:120]}", note=detail[:200])
        hook = self.ctx.get("on_task_event")
        if hook and snap:
            hook(snap, "escalated", detail)
