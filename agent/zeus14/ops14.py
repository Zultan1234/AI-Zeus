"""V014 operations: plans with a concept, consequences, factions and SCENES (hand-made compositions at measured
sites); every element's result goes into the operation record (planned -> live / FAILED); a failed element is a
redesign item, never quietly something smaller."""
from __future__ import annotations

import math

from zeus13.ops13 import PhaseRunner13, validate_plan13


def validate_plan14(plan: dict, resolve, budget_units=None, route_from=None, route_to=None) -> tuple[dict, list]:
    """V013 validation + composition elements (kept per phase) + concept / why / consequences / factions."""
    if not isinstance(plan, dict) or not isinstance(plan.get("phases"), list):
        from zeus6.designer import PlanError  # noqa: PLC0415
        raise PlanError("plan has no phases")
    comps, slim = [], []
    for ph in plan["phases"][:4]:
        els = ph.get("elements") or []
        mine = [e for e in els if isinstance(e, dict) and e.get("type") == "composition"]
        keep = [e for e in els if e not in mine] or [{"type": "hint", "message": str(ph.get("name") or "...")}]
        comps.append(mine)
        slim.append({**ph, "elements": keep})
    out, warns = validate_plan13({**plan, "phases": slim}, resolve, budget_units, route_from, route_to)
    for i, ph in enumerate(out["phases"]):
        for e in comps[i] if i < len(comps) else []:
            at = e.get("at") or e.get("location")
            p = None
            try:
                p = resolve(at) if at else None
            except Exception:  # noqa: BLE001
                p = None
            if p is None:
                warns.append(f"scene {e.get('want')!r} at unknown place {at!r} dropped")
                continue
            ph["elements"].append({"type": "composition", "want": str(e.get("want") or "outpost")[:60], "at": at, "pos": p,
                                   "side": e.get("side") if e.get("side") in ("east", "west", "independent", "civilian") else "east",
                                   "people": int(e.get("people", -1)) if str(e.get("people", -1)).lstrip("-").isdigit() else -1,
                                   "description": str(e.get("description") or "")[:120]})
        ph["elements"] = [x for x in ph["elements"] if not (x.get("type") == "hint" and x.get("message") == ph["name"] and len(ph["elements"]) > 1)]
    for k in ("concept", "why"):
        if plan.get(k):
            out[k] = str(plan[k])[:300]
    if isinstance(plan.get("concepts"), list):
        out["concepts"] = [str(c)[:160] for c in plan["concepts"][:3]]
    if isinstance(plan.get("consequences"), dict):
        out["consequences"] = {k: str(v)[:160] for k, v in plan["consequences"].items() if k in ("success", "failure", "delay")}
    if isinstance(plan.get("factions"), dict):
        out["factions"] = {k: str(v)[:60] for k, v in plan["factions"].items() if k in ("enemy", "friendly")}
    return out, warns


class PhaseRunner14(PhaseRunner13):
    def __init__(self, tools, world, memory, log, on_phase=None, deck=None, life=None, record=None):
        super().__init__(tools, world, memory, log, on_phase, deck, life)
        self.record = record
        self._comp_pos: list = []

    def deploy(self, ph) -> list:
        comps = [e for e in ph["elements"] if e.get("type") == "composition"]
        rest = [e for e in ph["elements"] if e not in comps]
        self._comp_pos = [e["pos"] for e in comps]
        results = []
        # scenes first, so auto-dressing knows where they stand
        for e in comps:
            r = self.tools.run("build_scene", {"want": e["want"], "at": e.get("at") if str(e.get("at", "")).lower().startswith("site:") else list(e["pos"][:2]),
                                                     "side": e["side"], "people": e.get("people", -1),
                                                     "description": e.get("description") or f"{e['want']} - {ph['name']}"}, "designer")
            results.append(f"composition: {str(r)[:140]}")
            self.log("game", f"  plan {ph['name']} scene {e['want']}: {str(r)[:140]}")
        saved = ph["elements"]
        ph["elements"] = rest
        try:
            results += super().deploy(ph) or []
        finally:
            ph["elements"] = saved
        if self.record is not None:
            for line in results:
                ty, _, txt = str(line).partition(": ")
                self.record.element_result(ph["name"], {"type": ty.strip()}, txt)
        return results

    def auto_decorate(self, ph):
        cur = list(getattr(self, "_cur_sets", []) or [])
        self._cur_sets = cur + list(self._comp_pos)
        return super().auto_decorate(ph)

    def content_check(self, ph) -> list:
        """A scene at an objective counts as content."""
        objs = [e for e in ph["elements"] if e["type"] == "objective"]
        comps = [e for e in ph["elements"] if e["type"] == "composition"]
        if objs and comps and all(any(math.dist(c["pos"][:2], o["pos"][:2]) <= float(o.get("radius") or 150) + 100 for c in comps) for o in objs):
            return []
        return super().content_check(ph)
