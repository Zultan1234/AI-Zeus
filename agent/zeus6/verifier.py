"""Verifier: checks in CODE whether a task really happened in the game.

The task officer (LLM) writes WHAT "done" means as criteria; this module measures it
against real engine facts (positions, alive counts, landed, who is in which vehicle,
transport/support stages reported by the mission). No model call - it cannot be talked
into "they're probably behind you".

Criteria (dicts):
  {"type": "transport_stage", "transport": "TR123", "stage": "complete"}
  {"type": "support_stage",   "support": "S4",      "stage": "done"}
  {"type": "vehicle_at",      "vehicle": "V7", "pos": [x, y], "radius": 60}
  {"type": "vehicle_landed",  "vehicle": "V7"}
  {"type": "players_aboard",  "vehicle": "V7", "players": ["mahdi"]}       (players optional = all)
  {"type": "group_at",        "group": "P3",   "pos": [x, y], "radius": 80}
  {"type": "group_alive",     "group": "P3",   "min": 1}
  {"type": "group_cleared",   "group": "P3"}            (V013: the enemy group is dead / gone = success)
  {"type": "player_at",       "player": "mahdi", "pos": [x, y], "radius": 100}
  {"type": "objective_state", "objective": "OBJ1", "state": "captured"}
"""
from __future__ import annotations

import math
import threading
import time

CRITERIA_TYPES = {"transport_stage", "support_stage", "vehicle_at", "vehicle_landed", "players_aboard",
                  "group_at", "group_alive", "group_cleared", "player_at", "objective_state"}
TRANSPORT_ORDER = ["tasked", "enroute_pickup", "at_pickup", "boarded", "at_dropoff", "complete", "returned"]
SUPPORT_ORDER = ["tasked", "enroute", "stuck", "arrived", "working", "done"]
TRANSPORT_TEXT = {"tasked": "tasked, getting airborne", "enroute_pickup": "en route to the pickup LZ",
                  "at_pickup": "on the ground at the pickup LZ, waiting for passengers",
                  "boarded": "passengers aboard, flying to the drop-off", "at_dropoff": "at the drop-off",
                  "complete": "passengers delivered", "returned": "back at base"}
SUPPORT_TEXT = {"tasked": "tasked, mounting up", "enroute": "driving in", "stuck": "held up - vehicle not moving",
                "arrived": "arrived and dismounted", "working": "working on it", "done": "job done"}


def km(d):
    return f"{d / 1000:.1f} km" if d >= 1000 else f"{int(d)} m"


def normalise(criteria, resolve, known=None) -> tuple[list, list]:
    """Validate criteria from the model; resolve location words to [x, y]. Returns (ok_list, errors).
    V007: stage names and transport/support ids are checked too (V006 playtest: an officer wrote stage
    "staging" and support "medic" - the task could never pass, timed out and a 2nd medic was sent)."""
    ok, errs = [], []
    known = known or {}
    for c in criteria or []:
        if not isinstance(c, dict) or c.get("type") not in CRITERIA_TYPES:
            errs.append(f"unknown criterion {c!r} (types: {', '.join(sorted(CRITERIA_TYPES))})")
            continue
        c = dict(c)
        if c["type"] == "transport_stage" and c.get("location") is not None and c.get("pos") is None:
            p = resolve(c["location"])                 # V013: a ride is checked against WHERE it was meant to go
            if p is not None:
                c["pos"] = [round(p[0]), round(p[1])]
                c["radius"] = float(c.get("radius") or 400)
            c.pop("location", None)
        if c["type"] in ("vehicle_at", "group_at", "player_at"):
            loc = c.get("pos", c.get("location"))
            p = resolve(loc) if loc is not None else None
            if p is None:
                errs.append(f"{c['type']}: unknown location {loc!r}")
                continue
            c["pos"] = [round(p[0]), round(p[1])]
            c.pop("location", None)
            c["radius"] = float(c.get("radius") or 80)
        need = {"transport_stage": ("transport", "stage"), "support_stage": ("support", "stage"),
                "vehicle_at": ("vehicle",), "vehicle_landed": ("vehicle",), "players_aboard": ("vehicle",),
                "group_at": ("group",), "group_alive": ("group",), "group_cleared": ("group",), "player_at": ("player",),
                "objective_state": ("objective", "state")}[c["type"]]
        miss = [k for k in need if not c.get(k)]
        if miss:
            errs.append(f"{c['type']}: missing {', '.join(miss)}")
            continue
        if c["type"] == "group_alive" and int(c.get("min", 1) or 0) < 1:
            c["type"] = "group_cleared"        # V013: "min 0" on a clear task = the group is wiped out (V012 counted that as a FAILURE)
            c.pop("min", None)
        if c["type"] == "transport_stage" and c["stage"] not in TRANSPORT_ORDER:
            errs.append(f"transport_stage: unknown stage {c['stage']!r} (use one of {', '.join(TRANSPORT_ORDER[1:])})")
            continue
        if c["type"] == "support_stage" and (c["stage"] not in SUPPORT_ORDER or c["stage"] == "stuck"):
            errs.append(f"support_stage: unknown stage {c['stage']!r} (use one of enroute, arrived, working, done)")
            continue
        for kind in ("transport", "support"):
            ids = known.get(kind)
            if c["type"] == f"{kind}_stage" and ids is not None and c[kind] not in ids:
                errs.append(f"{kind}_stage: unknown {kind} id {c[kind]!r} (known: {', '.join(sorted(ids)) or 'none'})")
                break
        else:
            ok.append(c)
    return ok, errs


def keys_of(tasks) -> list:
    ks = set()
    for t in tasks:
        for c in t.get("criteria") or []:
            for k in ("vehicle", "group"):
                if c.get(k):
                    ks.add(str(c[k]))
        for k in ("vehicle", "group"):
            if t.get("refs", {}).get(k):
                ks.add(str(t["refs"][k]))
    return sorted(ks)


def evaluate(task, status: dict, world) -> dict:
    """-> {passed, fatal, results:[{type, ok, detail, dist?}], public}"""
    items = (status or {}).get("items") or {}
    players = {p.get("name", "").lower(): p for p in (status or {}).get("players") or []}
    results, fatal = [], None
    with world._lock:
        trs = {**getattr(world, "transport_log", {}), **world.transports}
        sups = dict(world.supports)
    objs = {str(o.get("id", "")).upper(): o for o in world.objectives()}

    def item(k):
        return items.get(str(k), {"exists": False})

    for c in task.get("criteria") or []:
        ty, ok, detail, dist = c["type"], False, "", None
        if ty == "transport_stage":
            tr = trs.get(c["transport"]) or {}
            st = tr.get("stage", "unknown")
            reached = tr.get("reached") or ([st] if st else [])
            if st == "failed":
                fatal = f"transport failed: {tr.get('note', '')}"
            ok = any(TRANSPORT_ORDER.index(s) >= TRANSPORT_ORDER.index(c["stage"]) for s in reached if s in TRANSPORT_ORDER) \
                if c["stage"] in TRANSPORT_ORDER else st == c["stage"]
            detail = f"transport stage {st}"
            if ok and c.get("pos") and c["stage"] in ("at_dropoff", "complete", "returned") and tr.get("drop_pos"):
                dist = math.dist(tr["drop_pos"][:2], c["pos"][:2])     # V013: T2/T3 were "done" by a ride that went to HQ
                if dist > float(c.get("radius") or 400):
                    ok = False
                    detail += f", but its dropoff is {int(dist)} m from where this task needs it"
        elif ty == "support_stage":
            sp = sups.get(c["support"]) or {}
            st = sp.get("stage", "unknown")
            reached = sp.get("reached") or ([st] if st else [])
            if st == "failed":
                fatal = f"support failed: {sp.get('note', '')}"
            ok = any(SUPPORT_ORDER.index(s) >= SUPPORT_ORDER.index(c["stage"]) for s in reached if s in SUPPORT_ORDER and s != "stuck") \
                if c["stage"] in SUPPORT_ORDER else st == c["stage"]
            detail = f"support stage {st}" + (f" ({sp.get('note')})" if sp.get("note") else "")
        elif ty in ("vehicle_at", "vehicle_landed", "players_aboard"):
            it = item(c["vehicle"])
            if not it.get("exists") or it.get("alive") is False:
                fatal = f"vehicle {c['vehicle']} destroyed or gone"
                detail = "vehicle gone"
            elif ty == "vehicle_at":
                dist = math.dist(it["pos"][:2], c["pos"][:2])
                ok = dist <= c["radius"]
                detail = f"{it.get('name', c['vehicle'])} {km(dist)} from target"
            elif ty == "vehicle_landed":
                ok = bool(it.get("landed"))
                detail = "landed" if ok else f"airborne ({it.get('height', '?')} m)"
            else:
                aboard = [n.lower() for n in it.get("players") or []]
                want = [n.lower() for n in (c.get("players") or list(players))]
                ok = bool(want) and all(any(w == a or w in a for a in aboard) for w in want)
                detail = f"aboard: {', '.join(it.get('players') or []) or 'nobody'}"
        elif ty == "group_cleared":
            it = item(c["group"])
            alive = it.get("alive", 0) if it.get("exists") else 0
            ok = alive <= 0
            detail = "cleared" if ok else f"{alive} still alive"
        elif ty in ("group_at", "group_alive"):
            it = item(c["group"])
            alive = it.get("alive", 0) if it.get("exists") else 0
            if alive <= 0:
                fatal = f"group {c['group']} wiped out or gone"
                detail = "no one alive"
            elif ty == "group_alive":
                ok = alive >= int(c.get("min", 1))
                detail = f"{alive} alive"
            else:
                dist = math.dist(it["pos"][:2], c["pos"][:2]) if it.get("pos") else 1e9
                ok = dist <= c["radius"]
                detail = f"group {km(dist)} from target{' (mounted)' if it.get('inVehicle') else ''}"
        elif ty == "player_at":
            pl = next((p for n, p in players.items() if c["player"].lower() in n), None)
            if pl:
                dist = math.dist(pl["pos"][:2], c["pos"][:2])
                ok = dist <= c["radius"]
                detail = f"{pl['name']} {km(dist)} from target"
            else:
                detail = "player not found"
        elif ty == "objective_state":
            o = objs.get(str(c["objective"]).upper())
            ok = bool(o) and o.get("state") == c["state"]
            detail = f"objective {o.get('state') if o else 'missing'}"
        results.append({"type": ty, "ok": ok, "detail": detail, "dist": dist})

    passed = bool(results) and all(r["ok"] for r in results) and not fatal
    # V007: the code's own checks (support "done", transport "complete") are the authority - if they all
    # pass, the job is done even if an officer-written extra check can't be met
    dflt = [r for r, c in zip(results, task.get("criteria") or []) if c.get("source") == "default"]
    if not passed and not fatal and dflt and all(r["ok"] for r in dflt):
        passed = True
    return {"passed": passed, "fatal": fatal, "results": results, "public": public_text(task, results, trs, sups, fatal, passed)}


def public_text(task, results, trs, sups, fatal, passed) -> str:
    if fatal:
        return f"PROBLEM: {fatal}"
    if passed:
        return "complete (verified)"
    refs = task.get("refs") or {}
    parts = []
    if refs.get("transport") and refs["transport"] in trs:
        tr = trs[refs["transport"]]
        parts.append(f"{tr.get('name', 'transport')}: {TRANSPORT_TEXT.get(tr.get('stage'), tr.get('stage'))}")
    if refs.get("support") and refs["support"] in sups:
        sp = sups[refs["support"]]
        parts.append(f"{sp.get('name', 'support team')}: {SUPPORT_TEXT.get(sp.get('stage'), sp.get('stage'))}")
    for r in results:
        if not r["ok"] and r["dist"] is not None:
            parts.append(r["detail"])
            break
    if not parts:
        open_ = [r["detail"] for r in results if not r["ok"]]
        parts.append(open_[0] if open_ else "in progress")
    return "; ".join(parts)


def default_criteria(kind, refs, task) -> list:
    """Criteria the code adds on its own, so a task is checked even if the officer forgot."""
    out = []
    if refs.get("transport"):
        out.append({"type": "transport_stage", "transport": refs["transport"], "stage": "complete", "source": "default"})
    if refs.get("support"):
        out.append({"type": "support_stage", "support": refs["support"], "stage": "done", "source": "default"})
    if refs.get("move_group") and refs.get("move_to"):
        out.append({"type": "group_at", "group": refs["move_group"], "pos": refs["move_to"], "radius": 80, "source": "default"})
    return out


class Verifier(threading.Thread):
    """Checks active tasks every few seconds and calls back:
       on_progress(task, check)  on_done(task, check)  on_problem(task, reason, check)"""

    def __init__(self, board, world, query, cfg, on_done, on_problem, on_progress=None):
        super().__init__(daemon=True, name="verifier")
        self.board, self.world, self.query, self.cfg = board, world, query, cfg
        self.on_done, self.on_problem, self.on_progress = on_done, on_problem, on_progress
        self._stop = threading.Event()
        self._best: dict = {}        # (task, criterion idx) -> (best distance, time of last improvement)

    def stop(self):
        self._stop.set()

    def run(self):
        while not self._stop.is_set():
            time.sleep(float(self.cfg.get("verify_every_s", 5)))
            try:
                self.tick()
            except Exception as e:  # never die
                from zeus5.runtime import cprint
                cprint("warn", f"verifier: {type(e).__name__}: {e}")

    def tick(self, now=None):
        now = now or time.time()
        tasks = [t for t in self.board.open() if t["status"] == "active" and t.get("criteria")]
        if not tasks:
            return []
        keys = keys_of(tasks)
        status = self.query(f"[{keys!r}] call AIZ6_fnc_status".replace("'", '"')) if keys else {"ok": True, "items": {}, "players": []}
        if not isinstance(status, dict) or not status.get("ok"):
            return []                     # mission busy - try again next tick, never guess
        out = []
        for t in tasks:
            chk = evaluate(t, status, self.world)
            chk["t"] = now
            self.board.record_check(t["id"], chk)
            self.board.set_public(t["id"], chk["public"])
            reason = chk["fatal"]
            if not chk["passed"] and not reason:
                reason = self._stalled(t, chk, now)
            if not chk["passed"] and not reason and t.get("deadline") and now > t["deadline"]:
                reason = f"deadline passed ({t.get('deadline_min')} min) - {chk['public']}"
            if chk["passed"]:
                self.on_done(t, chk)
                out.append((t["id"], "done"))
            elif reason:
                self.on_problem(t, reason, chk)
                out.append((t["id"], "problem"))
            elif self.on_progress:
                self.on_progress(t, chk)
        return out

    def _stalled(self, t, chk, now):
        """A moving unit that has not got closer for stall_after_s is stuck. Transports waiting for
        passengers are not stalled (the mission tracks those stages itself)."""
        if t.get("refs", {}).get("transport"):
            return None
        limit = float(self.cfg.get("stall_after_s", 100))
        for i, r in enumerate(chk["results"]):
            if r["ok"] or r["dist"] is None or r["type"] == "player_at":
                continue
            k = (t["id"], t.get("attempts", 0), i)
            best, since = self._best.get(k, (1e12, now))
            if r["dist"] < best - 25:
                self._best[k] = (r["dist"], now)
            elif now - since > limit:
                self._best[k] = (r["dist"], now)
                return f"stalled: no progress for {int(limit)} s ({r['detail']})"
            else:
                self._best.setdefault(k, (best, since))
        return None
