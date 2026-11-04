"""V013 QUICK REQUESTS during an operation.

V012: the quick path answered every "give us a car / a heli / soldiers" in a second, in the middle of a fight, as
often as the per-player timers allowed. A real HQ doesn't work like that. Now:

  * BEFORE an operation, at HQ, or just messing around: as before (fast, per-player limits).
  * DURING an operation, away from HQ (config "quick"):
      vehicle / helicopter / soldiers -> "negative" in character, with a real alternative when there is one
                                         (a parked civilian car in a town nearby, the vehicle they came in)
      bring my vehicle                 -> only if it is close (they walk to it otherwise)
      transport                        -> not the quick path: HQ / the Director decide (it is part of the op)
      ammo / crate                     -> a supply DROP with a delay (a few minutes), at most every 20 min for the team
      medic / engineers                -> nearby help as before (a friendly unit close by), team-wide limit
      clear map                        -> always
    and at most `max_per_op` quick answers per operation for the whole team.
  * admins / god mode / operator skip all of it.
Also: "an ATTACK little bird / armed heli / gunship" means the armed version (V012 gave an unarmed MH-9).
"""
from __future__ import annotations

import math
import re
import threading
import time

from zeus10 import shortcut as sc10
from zeus10.shortcut import Request, Shortcut, parse

ARMED = re.compile(r"\b(armed|attack|guns?|gunship|rockets?|miniguns?|pylons?|cas|weapons?|with\s+guns|dap)\b", re.I)
ARMED_HELI = {"little bird": "AH-9 Pawnee", "littlebird": "AH-9 Pawnee", "mh-6": "AH-9 Pawnee", "mh6": "AH-9 Pawnee", "mh-9": "AH-9 Pawnee",
              "mh9": "AH-9 Pawnee", "hummingbird": "AH-9 Pawnee", "ghost hawk": "UH-80 Ghost Hawk", "": "AH-9 Pawnee"}
OBJECTIVE_WORDS = re.compile(r"\b(the\s+)?(objective|obj|ao|target\s+area|the\s+op|mission\s+area)\b", re.I)
HELI_ATTACK = re.compile(r"\b(attack|armed|gunship)\s+(little\s*bird|heli(copter)?|chopper|bird|hummingbird|mh-?[69])\b|"
                         r"\b(little\s*bird|heli(copter)?|chopper|hummingbird)\s+with\s+(guns|rockets|miniguns?|weapons)\b", re.I)

DEFAULT_QUICK = {"base_radius_m": 600, "max_per_op": 3, "team_gap_s": 240, "drop_delay_s": [150, 270], "drop_every_s": 1200,
                 "bring_near_m": 300,
                 "in_op": {"vehicle": "deny", "soldiers": "deny", "transport": "director", "bring_vehicle": "near", "crate": "drop",
                           "resupply": "drop", "medic": "allow", "engineers": "allow", "clear_map": "allow"}}

DENY_LINE = {
    "vehicle": "nothing spare out there mid-op. Work with what you've got",
    "soldiers": "no one to spare - every team is committed. Hold with what you have",
}


def parse13(text: str) -> Request | None:
    """V010 parse + the armed helicopter (V010 refused anything with 'attack' in it, or gave the unarmed one)."""
    t = str(text)
    if HELI_ATTACK.search(t) and sc10.FOR_ME.search(t) and sc10.REQUEST.search(t) and not sc10.NEGATION.search(t):
        m = sc10.HELI.search(t)
        model = ARMED_HELI.get(re.sub(r"\s+", " ", m.group(0).lower()) if m else "", "AH-9 Pawnee")
        return Request("vehicle", {"kind": "helicopter", "model": model, "armed": True})
    req = parse(t)
    if req is not None and req.kind == "vehicle" and req.args.get("kind") == "helicopter" and ARMED.search(t):
        req.args["model"] = ARMED_HELI.get((req.args.get("model") or "").lower(), "AH-9 Pawnee")
        if "Pawnee" not in req.args["model"] and "Ghost" not in req.args["model"]:
            req.args["model"] = "AH-9 Pawnee"
        req.args["armed"] = True
    if req is not None and req.kind == "transport" and OBJECTIVE_WORDS.search(t):
        req.args["dest"] = "objective"
    return req


class Shortcut13(Shortcut):
    def __init__(self, ctx, cfg, log=print):
        super().__init__(ctx, cfg, log)
        q = dict(DEFAULT_QUICK)
        q.update({k: v for k, v in (cfg.get("quick") or {}).items() if not k.startswith("_")})
        q["in_op"] = {**DEFAULT_QUICK["in_op"], **((cfg.get("quick") or {}).get("in_op") or {})}
        self.q = q
        self.op_count: dict = {}           # operation name -> quick answers given
        self.team_last = 0.0
        self.last_drop = 0.0

    # ------------------------------------------------------------ the moment
    def op_name(self) -> str | None:
        mem = self.ctx.get("memory")
        op = getattr(mem, "operation", None) if mem is not None else None
        if op:
            return str(op.get("name") or "op")
        board = self.ctx.get("board")
        try:
            if board is not None and board.active_count() > 0:
                return "tasks"
        except Exception:  # noqa: BLE001
            pass
        ph = self.ctx.get("phases")
        if ph is not None and getattr(ph, "plan", None):
            return "phases"
        return None

    def at_base(self, who) -> bool:
        st = self.ctx["state"]
        base = getattr(st, "base", None)
        p = self.player(who)
        if not base or not p or not p.get("pos"):
            return False
        return math.dist(p["pos"][:2], base[:2]) <= float(self.q["base_radius_m"])

    def privileged(self, who) -> bool:
        if who in (self.cfg.get("admins") or []):
            return True
        tools = self.ctx.get("tools")
        try:
            return bool(tools is not None and tools.god(who))
        except Exception:  # noqa: BLE001
            return False

    def restricted(self, who) -> str | None:
        """-> the operation name when the in-op rules apply to this player now, else None."""
        op = self.op_name()
        if not op or self.privileged(who) or self.at_base(who):
            return None
        return op

    def alternative(self, who) -> str:
        """A real alternative for a vehicle: a parked civilian car in a live town near him, or nothing."""
        life = self.ctx.get("life")
        p = self.player(who)
        if life is None or not p or not p.get("pos"):
            return ""
        try:
            town = life.nearest_with_cars(p["pos"], 1500)
        except Exception:  # noqa: BLE001
            town = None
        return f" There are civilian cars parked in {town} - some of them might still run." if town else ""

    def vehicle_near(self, who, max_m) -> bool:
        b = self.ctx.get("bridge") or getattr(self.ctx.get("tools"), "bridge", None)
        if b is None:
            return False
        name = str(who).replace('"', "")
        r = b.query(f'private _p = ["{name}"] call AIZ5_fnc_player; if (isNull _p) then {{0}} else {{ count ((_p nearEntities '
                    f'[["LandVehicle", "Air", "Ship"], {int(max_m)}]) select {{ alive _x && {{({{alive _x}} count crew _x) == 0}} }}) }}', timeout=5)
        return isinstance(r, (int, float)) and r > 0

    # ------------------------------------------------------------ checks
    def blocked(self, who: str, req: Request, now: float | None = None) -> str | None:
        why = super().blocked(who, req, now)
        if why:
            return why
        op = self.restricted(who)
        if not op:
            return None
        now = now or time.time()
        rule = self.q["in_op"].get(req.kind, "allow")
        if rule == "deny":
            return DENY_LINE.get(req.kind, f"no {req.kind} support during the operation") + "." + (self.alternative(who) if req.kind == "vehicle" else "")
        if rule == "near" and req.kind == "bring_vehicle":
            if not self.vehicle_near(who, float(self.q["bring_near_m"])):
                return "your vehicle is too far out - you'll have to walk back to it"
        if req.kind == "clear_map":
            return None
        if self.op_count.get(op, 0) >= int(self.q["max_per_op"]):
            return "that's all the support we can push to you this operation - make it work"
        if now - self.team_last < float(self.q["team_gap_s"]):
            return f"we just sent you something - next request in {self._mmss(float(self.q['team_gap_s']) - (now - self.team_last))}"
        if rule == "drop" and now - self.last_drop < float(self.q["drop_every_s"]):
            return f"the next supply drop isn't ready for another {self._mmss(float(self.q['drop_every_s']) - (now - self.last_drop))}"
        return None

    # ------------------------------------------------------------ handling
    def handle(self, who: str, text: str, channel: str = "side") -> bool:
        req = parse13(text)
        self._text_reply = channel == "global"
        if req is None:
            return False
        op = self.restricted(who)
        if op and self.q["in_op"].get(req.kind) == "director":
            self.log("hq", f"quick path: {req.kind} for {who} during {op} -> HQ / Director decide")
            return False                                # part of the operation: HQ / the Director answer it
        if req.kind == "transport" and req.args.get("dest") == "objective":
            dest = self.objective_word()
            if not dest:
                return False
            req.args["dest"] = dest
        why = self.blocked(who, req)
        if why:
            self.radio(who, f"Negative - {why}.")
            self.log("hq", f"quick path refused {req.kind} for {who}{' (in op ' + op + ')' if op else ''}: {why}")
            return True
        if op and self.q["in_op"].get(req.kind) == "drop":
            return self.supply_drop(who, req, op)
        if op:
            self.op_count[op] = self.op_count.get(op, 0) + 1
            self.team_last = time.time()
        return self._handle_parsed(who, req, text)

    def objective_word(self) -> str:
        mem = self.ctx.get("memory")
        op = getattr(mem, "operation", None) if mem is not None else None
        if op and op.get("area"):
            return str(op["area"])
        try:
            objs = self.ctx["state"].objectives()
        except Exception:  # noqa: BLE001
            objs = []
        live = [o for o in objs if str(o.get("state", "")).lower() not in ("captured", "destroyed", "done", "lost")]
        return str(live[0].get("id")) if live else ""

    def supply_drop(self, who, req, op) -> bool:
        lo, hi = (self.q.get("drop_delay_s") or [150, 270])[:2]
        delay = int(lo + (hi - lo) * 0.5)
        self.op_count[op] = self.op_count.get(op, 0) + 1
        self.team_last = self.last_drop = time.time()
        self.radio(who, f"Copy. Supply drop is being prepped - about {max(1, round(delay / 60))} minutes. Hold somewhere we can drop it.")
        self.log("hq", f"quick path: supply drop for {who} in {delay} s (op {op})")

        def go():
            ok, out, _ = self.execute(who, req)
            if ok:
                self.radio(who, "Supply drop is down next to you.")
            else:
                self.radio(who, "Negative on the drop - couldn't get it to you. Passing it up the chain.")
                d = self.ctx.get("director")
                if d is not None:
                    d.push_internal(f"EVENT: the supply drop for {who} failed ({str(out)[:120]}). Decide: another way, or tell_comms why not.")
        t = threading.Timer(delay, go)
        t.daemon = True
        t.start()
        return True

    def _handle_parsed(self, who, req, text) -> bool:
        """The V010 handle() body after parsing and checking (the in-op checks are already done)."""
        why = Shortcut.blocked(self, who, req)
        if why:
            self.radio(who, f"Negative - {why}.")
            self.log("hq", f"shortcut refused {req.kind} for {who}: {why}")
            return True
        ok, out, key = self.execute(who, req)
        if not ok:
            self.log("warn", f"shortcut {req.kind} for {who} failed once: {str(out)[:160]} - retrying")
            ok, out, key = self.execute(who, req)
        if not ok:
            self.radio(who, "Negative - I couldn't get that to you. Stand by, passing it up the chain.")
            director = self.ctx.get("director")
            if director is not None:
                director.push_internal(f"EVENT: {who} asked HQ for '{text[:80]}' ({req.kind}); the quick path failed twice "
                                       f"({str(out)[:160]}). Decide: another way, or tell_comms why not.")
            return True
        self.note(who, req.kind, key=key, count=req.args.get("count", 0) if req.kind == "soldiers" else 0)
        what = req.args.get("model") or {"helicopter": "a helicopter", "boat": "a boat"}.get(req.args.get("kind"), "a car")
        moved = re.sub(r"^MOVED\s+", "", str(req.args.get("result", "")))
        moved = re.sub(r"\s*\(V\d+\)\s*to\s*\[[^\]]*\]\s*-\s*", " is ", moved).replace(" (fallback spot)", "")
        line = self.OK_LINE[req.kind].format(moved=moved or "done", what=what[:1].upper() + what[1:], kind=req.args.get("kind", "ammo").capitalize(),
                                             dest=req.args.get("dest", "base"), count=req.args.get("count", 1),
                                             role=req.args.get("role", "rifleman"), s="s" if req.args.get("count", 1) > 1 else "")
        self.radio(who, "Copy, " + line)
        mem = self.ctx.get("memory")
        if mem is not None:
            mem.beat("shortcut", f"{who}: {req.kind} {req.args} -> {str(out)[:100]}")
        self.log("hq", f"shortcut {req.kind} for {who} ($0): {str(out)[:140]}")
        return True
