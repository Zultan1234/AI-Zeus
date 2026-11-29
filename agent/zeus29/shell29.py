"""V029 THE HUNT ("shell game", owner 2026-11-29): the target is not waiting at one fixed spot.

When a lead is done, the players learn that he is moved between houses in the final town. Three real, enterable
buildings there (300 m apart when possible) are marked with "?". He is placed at THE LAST ONE THEY CHECK:

* a place the players come close to while two or more places are still undecided is a DECOY - "warm": papers that
  say he was moved on (true: he was), and two guards at the first decoy;
* as soon as one place is left undecided, it is the REAL one; the decoy the players are closing on gets a car that
  pulls away from it and drives to the real place (once) - chase it or follow the clues;
* the real site (the stronghold, the hostage, the case) is built there only while every player is 300 m or more away
  (or after 3 minutes), the "?" markers go, and "Target" is marked.
With two teams, whichever place is checked last is the real one - both teams' work matters.

Everything is in the plan (plan["shell"]) and the op contract (contract["v029_shell"]), so a restart keeps it.
"""
from __future__ import annotations

import math
import time

from zeus5.dsl import sqf_value as sqv
from zeus5.runtime import cprint

FINAL_KINDS = ("rescue", "clear", "capture", "destroy")


# ====================================================================== planning
def plan_shell(plan: dict, prem: dict, env, c29: dict) -> list:
    """Adds plan["shell"] (3 candidate buildings in the final town) and hides the real place until it is decided."""
    from zeus28 import layout28  # noqa: PLC0415
    notes = []
    if not c29.get("shell_game", True):
        return notes
    r = layout28.roles(prem)
    final = r["final"]
    if final is None or final.get("kind") not in FINAL_KINDS or final["id"] not in (plan.get("sites") or {}):
        return notes
    fs = plan["sites"][final["id"]]
    town = fs.get("town") or ""
    centre = env.town_pos(town) or fs["pos"]
    gap = float(c29.get("shell_gap_m", 300))
    others = [v["pos"] for k, v in plan["sites"].items() if k != final["id"]]
    want = int(c29.get("shell_places", 3)) - 1
    rows = env.sites(centre, "building", n=16, min_m=0, max_m=float(c29.get("shell_radius_m", 700))) or []
    picked = []
    for need_pos, g in ((6, gap), (4, gap * 0.7), (3, 180.0)):
        for s in sorted(rows, key=lambda s: -min(layout28.positions_of(s), 12)):
            if len(picked) >= want:
                break
            if layout28.positions_of(s) < need_pos or s in picked:
                continue
            if all(math.dist(s["pos"][:2], q[:2]) >= g for q in [fs["pos"]] + [p["pos"] for p in picked]) and \
                    all(math.dist(s["pos"][:2], q[:2]) >= 600 for q in others):
                picked.append(s)
        if len(picked) >= want:
            break
    if len(picked) < 1:
        notes.append("hunt: no other building in town - the final site is fixed")
        return notes
    for s in picked:
        env.use(s.get("id"), final["id"])
    cands = [{"id": "S1", "pos": [round(fs["pos"][0]), round(fs["pos"][1])], "words": fs.get("words") or "a building"}]
    for i, s in enumerate(picked):
        cands.append({"id": f"S{i + 2}", "pos": [round(s["pos"][0]), round(s["pos"][1])], "words": layout28.building_words(s)})
    hostage = next((c.get("name") for c in prem.get("characters") or [] if isinstance(c, dict) and c.get("role") == "hostage"), "")
    plan["shell"] = {"final": final["id"], "town": town, "cands": cands, "who": hostage or "the target"}
    moved = f"They keep moving {hostage or 'him'} between houses in {town} - check them."
    for ph in plan.get("phases") or []:
        for e in ph.get("elements") or []:
            if e.get("_for") == final["id"]:
                e["_shell"] = True
            for k in ("text", "informant_knowledge"):
                if isinstance(e.get(k), str) and "The place:" in e[k]:
                    e[k] = e[k].split("The place:")[0].strip() + " " + moved
            it = e.get("intel")
            if isinstance(it, dict):
                if isinstance(it.get("text"), str) and "The place:" in it["text"]:
                    it["text"] = it["text"].split("The place:")[0].strip() + " " + moved
                it.pop("reveal_pos", None)
            if e.get("reveal_pos") is not None and e.get("_for") != final["id"]:
                e.pop("reveal_pos", None)
    plan["secrets"] = [f"{hostage or 'The target'} is moved between {len(cands)} houses in {town} ({', '.join(c['id'] for c in cands)}); "
                       f"he ends up in the LAST one the players check (code decides - never tell anyone where)."]
    notes.append(f"hunt: {len(cands)} possible places in {town}")
    return notes


# ====================================================================== play
class Shell:
    def __init__(self, ctx, cfg):
        self.ctx = ctx
        c = cfg.get("v029") or {}
        self.approach_m = float(c.get("shell_approach_m", 350))
        self.check_m = float(c.get("shell_check_m", 30))
        self.far_m = float(c.get("shell_build_far_m", 300))
        self.wait_s = float(c.get("shell_build_wait_s", 180))
        self.drawn: list = []

    # ------------------------------------------------------------------ state
    def _state(self, op):
        plan = op.get("plan") or {}
        sh = plan.get("shell")
        if not sh:
            return None
        c = op.get("contract") or {}
        st = c.get("v029_shell")
        if not st:
            st = {"cands": [dict(x, state="unknown", checked=False) for x in sh["cands"]], "real": None, "real_t": 0, "built": False,
                  "runner": False, "guards": 0, "started": False}
        return st

    def _save(self, ctl, op, st):
        c = dict(op.get("contract") or {})
        c["v029_shell"] = st
        ctl.store.update_op(op["id"], contract=c)
        op["contract"] = c

    def _players(self):
        s = self.ctx.get("state")
        return [p for p in (s.players() if s is not None else []) if p.get("pos") and p.get("alive", True)]

    # ------------------------------------------------------------------ the tick (from the controller's ACTIVE step)
    def tick(self, ctl, op) -> bool:
        st = self._state(op)
        if st is None:
            return False
        sh = op["plan"]["shell"]
        fo = next((o for o in ctl.store.objectives(op["id"]) if o["id"] == sh["final"]), None)
        if fo is None:
            return False
        if fo["status"] == "done" or fo["status"] == "failed":
            if self.drawn:
                self._undraw()
            return False
        if fo["status"] != "active":
            return False
        changed = False
        if not st["started"]:
            st["started"] = True
            changed = True
            cprint("op", f"V029 hunt: {len(st['cands'])} possible places in {sh['town']} - he will be at the last one checked")
        pls = self._players()
        for c in st["cands"]:
            d = min((math.dist(p["pos"][:2], c["pos"]) for p in pls), default=1e9)
            if c["state"] == "unknown" and d <= self.approach_m:
                undecided = [x for x in st["cands"] if x["state"] == "unknown"]
                if len(undecided) >= 2:
                    c["state"] = "decoy"
                    self._dress_decoy(ctl, op, st, c, sh)
                    left = [x for x in st["cands"] if x["state"] == "unknown"]
                    if len(left) == 1:
                        self._decide(st, left[0], sh)
                        if not st["runner"]:
                            st["runner"] = self._runner(c, left[0])
                else:
                    self._decide(st, c, sh)
                changed = True
            if not c["checked"] and d <= self.check_m:
                c["checked"] = True
                changed = True
                cprint("op", f"V029 hunt: {c['id']} ({c['words']}) checked - {c['state']}")
        if st["real"] and not st["built"]:
            real = next(x for x in st["cands"] if x["id"] == st["real"])
            far = all(math.dist(p["pos"][:2], real["pos"]) >= self.far_m for p in pls)
            if far or time.time() - float(st["real_t"] or 0) > self.wait_s:
                self._build_real(ctl, op, real, sh)
                st["built"] = True
                changed = True
        if changed:
            self._save(ctl, op, st)
        self._draw(st, sh)
        return changed

    def _decide(self, st, c, sh):
        c["state"] = "real"
        st["real"], st["real_t"] = c["id"], time.time()
        cprint("op", f"V029 hunt: the last undecided place is {c['id']} ({c['words']} in {sh['town']}) - he is there now")

    # ------------------------------------------------------------------ what the players find
    def _dress_decoy(self, ctl, op, st, c, sh):
        n = len([e for e in ctl.store.elements(op["id"]) if str(e["id"]).startswith("H")]) + 1
        base = {"_for": sh["final"], "_phase": "Hunt", "_trigger": "start", "_phase_start": False, "_v029_decoy": c["id"]}
        els = [{"type": "intel", "pos": c["pos"], "item": "documents", "title": "Papers",
                "text": f"Moved {sh['who']} on from here. Still in {sh['town']}."}]
        if st["guards"] < 1:
            els.append({"type": "force", "side": "east", "composition": "sentries", "pos": c["pos"], "posture": "defend", "radius": 20,
                        "description": f"two men left behind at {c['words']} in {sh['town']}"})
            st["guards"] += 1
        for i, e in enumerate(els):
            ctl.store.put_element(op["id"], {"id": f"H{n}.{i + 1}", "role": e["type"], "spec": dict(e, **base), "build": "planned",
                                             "required": False})
        cprint("op", f"V029 hunt: {c['id']} is a decoy - papers" + (" and two guards" if len(els) > 1 else "") + " there")

    def _runner(self, frm, to) -> bool:
        tools = self.ctx.get("tools")
        try:
            r = tools._q(f"[{sqv(frm['pos'])}, {sqv(to['pos'])}, \"east\"] call AIZ29_fnc_runner", timeout=10)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 hunt runner: {e}")
            return False
        if isinstance(r, dict) and r.get("ok"):
            cprint("game", f"V029 hunt: a car ({r.get('vehicle')}, 2 men) pulls away from {frm['id']} towards {to['id']}")
            reg = self.ctx.get("registry")
            if reg is not None:
                try:
                    reg.event("runner", f"a car pulled away from {frm['words']} towards {to['words']}", str(r.get("vehicle") or ""), "game")
                except Exception:                          # noqa: BLE001
                    pass
            return True
        cprint("hb", f"V029 hunt: no getaway car ({r})")
        return False

    def _build_real(self, ctl, op, real, sh):
        from zeus28.ops28 import update_obj  # noqa: PLC0415
        pos = list(real["pos"])
        for e in ctl.store.elements(op["id"]):
            sp = e["spec"]
            if not sp.get("_shell"):
                continue
            spec = dict(sp, _shell_ready=True)
            if spec.get("pos") is not None and not isinstance(spec.get("pos"), str):
                spec["pos"] = pos
            ctl.store.update_element(op["id"], e["id"], spec=spec)
        for o in ctl.store.objectives(op["id"]):
            if o["id"] == sh["final"]:
                o["site"] = dict(o.get("site") or {}, pos=pos, desc=f"{real['words']} in {sh['town']}")
                s = dict(o.get("success") or {})
                if s.get("pos") and s.get("type") in ("players_near", "search_near"):
                    s["pos"] = pos
                    o["success"] = s
                o["info"] = dict(o.get("info") or {}, shell_real=real["id"])
                update_obj(ctl.store, op["id"], o)
        cprint("op", f"V029 hunt: the real site is built at {real['id']} ({real['words']}) - out of the players' sight")

    # ------------------------------------------------------------------ the map: "?" at the places not checked yet, then "Target"
    def marker_items(self, op) -> list:
        return []                                          # drawn by _draw (its own markers, refreshed every tick)

    def _items(self, st, sh) -> list:
        items = []
        if st["built"]:
            real = next(x for x in st["cands"] if x["id"] == st["real"])
            items.append(["aiz11_v29_hunt_target", "ICON", "mil_objective", "ColorRed", real["pos"], [1, 1], "Target", 1, "Solid", 0])
            return items
        for i, c in enumerate(st["cands"]):
            if not c["checked"]:
                items.append([f"aiz11_v29_hunt_{i}", "ICON", "hd_unknown", "ColorOrange", c["pos"], [0.8, 0.8], str(i + 1), 1, "Solid", 0])
        return items

    def _draw(self, st, sh):
        items = self._items(st, sh)
        names = [i[0] for i in items]
        sig = [(i[0], tuple(i[4]), i[6]) for i in items]
        if sig == getattr(self, "_sig", None):
            return
        self._sig = sig
        tools = self.ctx.get("tools")
        try:
            gone = [n for n in self.drawn if n not in names]
            if gone:
                tools._q(f"[{sqv(gone)}] call AIZ11_fnc_mapDelete", timeout=6)
            if items:
                tools._q(f"[{sqv(items)}] call AIZ11_fnc_mapDraw", timeout=6)
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 hunt markers: {e}")
        self.drawn = names

    def _undraw(self):
        try:
            self.ctx["tools"]._q(f"[{sqv(self.drawn)}] call AIZ11_fnc_mapDelete", timeout=6)
        except Exception:                                  # noqa: BLE001
            pass
        self.drawn, self._sig = [], None


def install(ctx, cfg, ctl, v29):
    sh = Shell(ctx, cfg)
    v29["shell"] = sh
    orig_due = ctl._trigger_due

    def trigger_due(op, spec):
        if spec.get("_shell") and not spec.get("_shell_ready") and ((op.get("plan") or {}).get("shell")):
            return False                                   # the real site waits until the hunt has decided where it is
        return orig_due(op, spec)

    ctl._trigger_due = trigger_due
    orig_active = ctl._step_active

    def step_active(op):
        try:
            if sh.tick(ctl, op):
                op = ctl.store.op(op["id"]) or op
        except Exception as e:                             # noqa: BLE001
            cprint("warn", f"V029 hunt: {type(e).__name__}: {e}")
        return orig_active(op)

    ctl._step_active = step_active
    return sh
