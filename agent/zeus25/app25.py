"""V025 wiring on top of V024: diversions that really happen on the way (zeus25/travel25.py), one building to clear
room by room in every operation, a clean map, and the fixes from the V024 playtest logs (zeus25/ops25.py)."""
from __future__ import annotations

import math
import time
import threading

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus24 import app24
from zeus24.app24 import Brain24
from zeus25 import ops25, travel25

V025_RULES = """

V025 - AFTER THE V024 PLAYTEST (these override anything above):
- DIVERSIONS ON THE WAY are placed by the game itself while the players travel (you get "DIVERSION on the way: ...").
  Never announce one. If it came from the plan, dress it to match the plan (brief_npc: name, persona, what he knows).
  Do not place your own roadside events during an operation - they are handled.
- CLOSE QUARTERS: every operation has a building to clear room by room. When the players are inside, short callouts
  only if they ask ("two upstairs, one by the back door" - only what someone could really know).
- KITS: give_kit dresses a player in a unit class's full loadout (or puts a box with exactly that kit at his feet).
  The engine CAN do it - never say otherwise.
- VEHICLES: a swapped vehicle stays in the old one's place. Do not move a vehicle nobody asked you to move.
- "GO": any player's go/start starts a waiting operation - you don't need to ask for an admin.
- LOCATIONS: you can use 'objective:O2' or 'vehicle:V12' as a location.
"""
V025_TOOLS = ["give_kit"]


class Brain25(Brain24):
    def system(self):
        return super().system() + V025_RULES

    def tools_for(self, trig: str) -> list:
        out = super().tools_for(trig)
        import zeus_v020 as z  # noqa: PLC0415
        for n in V025_TOOLS:
            if n in z.T and n not in out:
                out.append(n)
        return out


def progress_markers(start, done, cur, cur_name) -> list:
    """V025: the current objective, small blue arrows to it, and only the LAST finished leg in grey (V024 kept every leg:
    '3 done, 6 markers')."""
    done = list(done)
    if len(done) > 1:
        start, done = done[-2], done[-1:]
    return _v24_progress(start, done, cur, cur_name)


_v24_progress = app24.progress_markers


def setup(ctx, cfg):
    v = ctx["v022"]
    ops25.install(ctx, cfg, v)
    app24.progress_markers = progress_markers
    div = travel25.Diversions(ctx, cfg, cprint)
    ctx["diversions"] = div
    div.start()
    threading.Thread(target=_monitor, args=(ctx, cfg), daemon=True, name="v025-monitor").start()
    c25 = cfg.get("v025") or {}
    cprint("system", f"V025: diversions on the way ({int(c25.get('diversions', 2))} per op, really placed) | a building to clear "
                     f"room by room in every op | map janitor | 'go' works for every player | give_kit | /note")


def _monitor(ctx, cfg):
    ctl = ctx.get("controller")
    tools = ctx["tools"]
    c25 = cfg.get("v025") or {}
    cap = int(c25.get("max_markers", 8))
    seen: dict = {}
    last_j = 0.0
    while True:
        time.sleep(5)
        try:
            if not ctx["state"].ready():
                continue
            ops25.hq_learns(ctx, ctl, seen)
            now = time.time()
            if now - last_j < 20:
                continue
            last_j = now
            near = []
            cur = ctl.store.current_op() if ctl is not None else None
            if cur and cur.get("state") == "ACTIVE":
                objs = ctl.store.objectives(cur["id"])
                act = [o for o in objs if o["status"] == "active" and not o.get("optional")] or [o for o in objs if o["status"] == "active"]
                if act:
                    near = list(((act[0].get("site") or {}).get("pos") or [])[:2])
            r = tools._q(f"[{sqv(['aiz11_v24_', 'aiz11_v25_', 'aiz11_v23_'])}, {sqv(near)}, 350, {cap}] call AIZ25_fnc_mapJanitor",
                         timeout=8)
            if isinstance(r, dict) and r.get("hidden"):
                cprint("game", f"V025 map: {r['hidden']} old marker(s) hidden ({r.get('visible')} of Zeus's own still shown)")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V025 monitor: {e}")


def _dist(a, b):
    return math.dist(a[:2], b[:2])
