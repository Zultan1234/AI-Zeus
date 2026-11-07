"""V014 ACTION LIFECYCLE: requested -> accepted -> executing -> verified / failed.

A bridge acknowledgement means a command arrived, not that a squad stands there or a scene is usable. Every
world-changing tool call gets an id (A17). When the tool answers OK, the keys in its answer (P12, V7, C31, N40...)
are checked in the game after a few seconds (the registry's live sync / one status query). Missing -> FAILED, and the
Director hears "A17 spawn_vehicle: V7 not found in the game" instead of telling the players it happened.
Refusals are recorded as failed at once. No automatic retries: the Director decides (bounded by the duplicate guard).
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque

WORLD_TOOLS = {"spawn_units", "place_units", "spawn_vehicle", "build_set", "place_composition", "build_scene", "garrison_building", "hostage_situation",
               "place_intel", "transport", "send_support", "ied", "teleport", "move_vehicle", "delete_object", "place_composition_raw",
               "scatter_props", "build_course", "convoy", "sniper_team", "mortar_team", "spawn_object", "set_objective"}
KEY = re.compile(r"\b([PVCNK]\d{1,5})\b")
BAD = ("REFUSED", "INVALID", "FAILED", "NOT", "UNKNOWN", "NO_", "tool error", "TOO_HEAVY", "WHICH", "ALREADY", "skipped")


class ActionLog:
    def __init__(self, ctx, cfg, log=None):
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        self.seq = 0
        self.items: deque = deque(maxlen=120)
        self._lock = threading.Lock()
        self.verify_after = float((cfg.get("actions") or {}).get("verify_after_s", 6))

    def begin(self, name, args, who) -> dict | None:
        if name not in WORLD_TOOLS:
            return None
        with self._lock:
            self.seq += 1
            a = {"id": f"A{self.seq}", "tool": name, "who": who, "status": "requested", "t": time.time(), "keys": [], "note": "",
                 "what": str(args.get("what") or args.get("composition") or args.get("set") or args.get("description") or "")[:60]}
            self.items.append(a)
        return a

    def end(self, a, out: str):
        if a is None:
            return out
        if str(out).startswith(BAD):
            a["status"], a["note"] = "failed", str(out)[:120]
            return out
        a["status"] = "executing"
        if a["tool"] in ("delete_object", "teleport", "move_vehicle", "set_objective"):
            a["status"] = "verified"
            return out
        a["keys"] = list(dict.fromkeys(KEY.findall(str(out))))[:6]
        if not a["keys"]:
            a["status"] = "accepted"
            return out
        t = threading.Timer(self.verify_after, self._verify, args=(a,))
        t.daemon = True
        t.start()
        return out

    def _verify(self, a):
        tools = self.ctx.get("tools")
        if tools is None:
            return
        keys = a["keys"]
        r = tools._q("[" + ", ".join(f'"{k}"' for k in keys) + "] apply { private _o = [_x] call AIZ5_fnc_obj; if (isNil \"_o\") then { false } else { "
                     "if (_o isEqualType grpNull) then { !isNull _o && {({alive _x} count units _o) > 0} } else { !isNull _o } } }", timeout=6)
        if not isinstance(r, list) or len(r) != len(keys):
            a["status"] = "accepted"
            return
        missing = [k for k, ok in zip(keys, r) if not ok]
        if missing and len(missing) == len(keys):
            a["status"], a["note"] = "failed", f"{', '.join(missing)} not found in the game {int(self.verify_after)} s later"
            self.log("warn", f"action {a['id']} {a['tool']}: {a['note']}")
            d = self.ctx.get("director")
            if d is not None and a["who"] not in ("operator",):
                d.push_internal(f"ACTION {a['id']} {a['tool']} ({a['what']}) FAILED verification: {a['note']}. It is NOT in the game - "
                                f"don't report it as done; redo it another way or tell the players honestly.")
        else:
            a["status"] = "verified"
            if missing:
                a["note"] = f"partly: {', '.join(missing)} missing"

    def brief(self, n=6) -> str:
        with self._lock:
            bad = [a for a in self.items if a["status"] == "failed"][-n:]
        return "; ".join(f"{a['id']} {a['tool']} {a['what'][:30]}: {a['note'][:70]}" for a in bad)

    def stats(self) -> dict:
        with self._lock:
            out = {}
            for a in self.items:
                out[a["status"]] = out.get(a["status"], 0) + 1
        return out
