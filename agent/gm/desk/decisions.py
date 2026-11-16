"""Decision records (moved from V020P curator/desk.py, unchanged)."""
from __future__ import annotations


def standdown_reason(asmt: dict) -> str:
    sd = asmt.get("standdown") or {}
    src, ev = sd.get("source"), sd.get("evidence") or ""
    if src == "host marker":
        return "host marked /fun: stand down"
    if src == "mind":
        return f"the model asked to stand down: {ev}"
    return f"players look like they are having fun ({ev}): stand down" if ev else "players look like they are having fun: stand down"


def record(desk, trigger: str, asmt: dict, now: float) -> dict:
    desk.n += 1
    return {"id": f"D{desk.n}", "trigger": trigger, "t": now, "phase": asmt["phase"], "belief": asmt["belief"],
            "features": asmt["features"], "standdown": asmt.get("standdown"), "drought": asmt.get("drought"),
            "vetoes": desk.active_vetoes(asmt, now), "shadow": True}


def done(desk, rec: dict) -> dict:
    desk.decisions.append(rec)
    return rec
