"""V026 wiring on top of V025: honest tasks (zeus26/objectives26.py), a diversion on every journey that can't be missed
(zeus26/travel26.py), a calmer map, human AI aim, distant fights and flybys, vehicles that don't explode on spawn, a
gun that sits IN the truck bed, and vehicle colours that are real."""
from __future__ import annotations

import math
import random
import re
import threading
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint
from zeus24 import app24
from zeus25.app25 import Brain25
from zeus26 import objectives26, travel26

V026_RULES = """

V026 - AFTER THE V025 PLAYTEST (these override anything above):
- A TASK IS DONE ONLY WHEN operation_status SAYS SO. A player walking into a zone, respawning at HQ or being teleported
  finishes nothing ("case is home" was said when a player respawned at HQ - never again). "objective ... captured" from
  the game only means someone is in its zone.
- MEET tasks need a real talk: the person stands where the task marker is, with a "Talk to <name>" action. Never move,
  teleport or kill him. If players ask where he is, give directions; the marker is on him.
- COLOURS: never say a vehicle's colour unless the spawn result says it (a 'white van' came out tan). Ask for a colour in
  the description and the game paints it if that vehicle has that paint - the result tells you.
- MAP: no route lines and no second marker on the current task - the task marker and its small arrows are enough.
- AMBIENCE: distant fights and flybys are made by the game during operations - don't build your own.
"""
COLOURS = ("white", "black", "red", "blue", "green", "tan", "sand", "olive", "grey", "gray", "yellow", "orange", "brown", "desert",
           "woodland", "camo", "khaki", "beige", "silver")
CREATE_AGENTS = ("designer", "controller", "twists")


class Brain26(Brain25):
    def system(self):
        return super().system() + V026_RULES


def progress_markers(start, done, cur, cur_name) -> list:
    """V026: the current task and two small arrows from the LAST finished task to it (turned the right way now - V025's
    icons were never rotated). Nothing from HQ or from the players."""
    items = []
    if cur and done:
        a, b = list(done[-1]), list(cur)
        if math.dist(a, b) >= 150:
            brg = round(app24._bearing(a, b))
            for j, f in enumerate((0.35, 0.7)):
                p = [round(a[0] + (b[0] - a[0]) * f), round(a[1] + (b[1] - a[1]) * f)]
                items.append([f"aiz11_v24_arr_0_{j}", "ICON", "mil_arrow", "ColorBlue", p, [0.5, 0.5], "", 0.85, "Solid", brg])
    if cur:
        items.append(["aiz11_v24_cur", "ICON", "mil_objective", "ColorRed", [round(cur[0]), round(cur[1])], [0.9, 0.9],
                      str(cur_name)[:28], 1, "Solid", 0])
    return items


def setup(ctx, cfg):
    c26 = cfg.get("v026") or {}
    v26 = ctx.setdefault("v026", {})
    objectives26.install(ctx, cfg, v26)
    app24.progress_markers = progress_markers
    old = ctx.get("diversions")
    if old is not None:
        old._stop.set()                                    # V025's runner: replaced by the per-journey one
    div = travel26.Diversions26(ctx, cfg, cprint)
    ctx["diversions"] = div
    div.start()
    _tools(ctx, cfg)
    threading.Thread(target=_monitor, args=(ctx, cfg), daemon=True, name="v026-monitor").start()
    if c26.get("ambience", True):
        threading.Thread(target=_ambience, args=(ctx, cfg), daemon=True, name="v026-ambience").start()
    cprint("system", "V026: honest tasks (meet = talk, search = search, home = travelled) | a diversion on every journey | "
                     f"AI aim {c26.get('ai_accuracy', 0.18)} | distant fights + flybys | map arrows turned | spawn guard | bed seat")


# ---------------------------------------------------------------------- tools
def _tools(ctx, cfg):
    from zeus23 import tools23  # noqa: PLC0415
    tools = ctx["tools"]
    inner = tools.run

    def run(name, args, agent_name="director"):
        args = dict(args or {})
        if name == "directions":
            args["mark"] = False
        if name == "mark" and not args.get("remove"):
            purpose = str(args.get("purpose") or "")
            if purpose == "route":
                return "REFUSED: route lines are off (the owner: no lines from the players to the task). Give the way in words."
            if purpose in ("objective", "meet"):
                cur = _current_task_pos(ctx)
                try:
                    at = list(tools._loc(args.get("at"))[:2]) if args.get("at") else None
                except ValueError:
                    at = None
                if cur and at and math.dist(cur, at) < 250:
                    return "NOT NEEDED: the current task already has its marker there (one marker per task)."
        out = inner(name, args, agent_name)
        s = str(out)
        if s.startswith("REFUSED (no pop-in): a player can see") and str(agent_name).split(":")[0] in CREATE_AGENTS:
            near = _nearest_player_m(ctx, tools, args)
            if near is not None and near > 350:
                prev = tools23._turn(ctx)
                tools23.set_turn(ctx, {"kind": "chat", "text": "please spawn it", "who": str(agent_name)})
                try:
                    out = inner(name, args, agent_name)
                finally:
                    tools23.set_turn(ctx, prev or None)
                cprint("game", f"V026: {name} for the {agent_name} built anyway - nearest player {int(near)} m away (no pop-in at that range)")
                s = str(out)
        if name == "spawn_vehicle" and not s.startswith(("REFUSED", "FAILED", "INVALID", "NO_")):
            out = _paint(tools, args, s)
        return out

    tools.run = run


def _paint(tools, args, out):
    m = re.search(r"key (V\d+)", out)
    if not m:
        return out
    blob = " ".join(str(args.get(k) or "") for k in ("description", "expect", "what")).lower()
    word = next((c for c in COLOURS if re.search(r"\b" + c + r"\b", blob)), "")
    if not word:
        return out + " (colour: not chosen - don't name its colour)"
    r = tools._q(f"[{sqv(m.group(1))}, {sqv('grey' if word == 'gray' else word)}] call AIZ26_fnc_paint", timeout=8)
    if isinstance(r, dict) and r.get("painted"):
        return out + f" PAINTED: {r['painted']}."
    looks = ", ".join((r or {}).get("looks") or []) if isinstance(r, dict) else ""
    return out + (f" NOT {word}: this vehicle has no {word} paint" + (f" (its looks: {looks})" if looks else "")
                  + f" - don't call it {word}.")


def _current_task_pos(ctx):
    ctl = ctx.get("controller")
    cur = ctl.store.current_op() if ctl is not None else None
    if not cur or cur.get("state") != "ACTIVE":
        return None
    objs = ctl.store.objectives(cur["id"])
    act = [o for o in objs if o["status"] == "active" and not o.get("optional")] or [o for o in objs if o["status"] == "active"]
    p = ((act[0].get("site") or {}).get("pos") or [])[:2] if act else []
    return p or None


def _nearest_player_m(ctx, tools, args):
    loc = args.get("location") or args.get("at") or args.get("near") or args.get("where") or args.get("building")
    try:
        p = list(tools._loc(loc)[:2])
    except Exception:                                      # noqa: BLE001
        return None
    pls = [pl["pos"][:2] for pl in ctx["state"].players() if pl.get("pos")]
    return min((math.dist(p, q) for q in pls), default=None)


# ---------------------------------------------------------------------- monitor: skill, meet people, jumps
def _monitor(ctx, cfg):
    c26 = cfg.get("v026") or {}
    skill = [float(c26.get("ai_accuracy", 0.18)), float(c26.get("ai_shake", 0.22)), float(c26.get("ai_spot", 0.65))]
    ctl = ctx.get("controller")
    tools = ctx["tools"]
    meet_state: dict = {}
    last_skill = 0.0
    while True:
        time.sleep(4)
        try:
            if not ctx["state"].ready():
                continue
            j = (ctx.get("v026") or {}).get("jumps")
            if j is not None:
                j.update([p for p in ctx["state"].players() if p.get("pos")])
            if time.time() - last_skill > 120:
                r = tools._q(f"[{sqv(skill)}] call AIZ26_fnc_skill", timeout=8)
                if isinstance(r, dict) and r.get("ok") and not last_skill:
                    cprint("game", f"V026: AI aim set to accuracy {skill[0]}, shake {skill[1]}, spotting {skill[2]} ({r.get('set')} units now)")
                last_skill = time.time()
            if ctl is not None:
                objectives26.meet_upkeep(ctx, ctl, meet_state)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V026 monitor: {e}")


# ---------------------------------------------------------------------- distant fights and flybys
def pick_ambience(rng=random.random) -> str:
    x = rng()
    return "fight" if x < 0.55 else ("boom" if x < 0.8 else "flyby")


def _ambience(ctx, cfg):
    c26 = cfg.get("v026") or {}
    every = float(c26.get("ambience_every_s", 150))
    tools = ctx["tools"]
    ctl = ctx.get("controller")
    nxt = time.time() + every
    while True:
        time.sleep(5)
        try:
            if time.time() < nxt or not ctx["state"].ready():
                continue
            nxt = time.time() + every * (0.6 + random.random() * 0.8)
            cur = ctl.store.current_op() if ctl is not None else None
            if not cur or cur.get("state") != "ACTIVE":
                continue
            div = ctx.get("diversions")
            v = div.view() if div is not None else {}
            if v.get("contact"):
                continue                                   # a real fight is loud enough
            pls = [p["pos"][:2] for p in ctx["state"].players() if p.get("pos")]
            if not pls:
                continue
            c = [sum(p[0] for p in pls) / len(pls), sum(p[1] for p in pls) / len(pls)]
            what = pick_ambience()
            side = "east" if (what != "flyby" or random.random() < 0.6) else "west"
            avoid = _current_task_pos(ctx) or []
            r = tools._q(f"[{sqv([round(c[0]), round(c[1])])}, {sqv(what)}, \"\", {sqv(side)}, {sqv([round(x) for x in avoid])}] "
                         f"call AIZ26_fnc_ambient", timeout=10)
            if isinstance(r, dict) and r.get("code") == "NO_AIR" and side == "east":
                r = tools._q(f"[{sqv([round(c[0]), round(c[1])])}, \"flyby\", \"\", \"west\", []] call AIZ26_fnc_ambient", timeout=10)
            cprint("game", f"V026 ambience: {what} -> {r}")
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V026 ambience: {e}")
