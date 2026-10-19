"""Minimal technical checks on an action summary (simulator logic test and engine results)."""
from __future__ import annotations


def _prims(impl):
    out = {}

    def walk(b):
        for st in b or []:
            if st.get("op") == "call":
                out[st.get("id")] = st.get("primitive")
            for k in ("then", "else", "body"):
                walk(st.get(k))
    walk(impl.get("steps", []))
    return out


def verify_summary(summary: dict, impl: dict) -> list[str]:
    """Returns a list of problems (empty = technically OK)."""
    issues = []
    if summary.get("status") != "done":
        e = summary.get("error") or []
        return [f"status {summary.get('status')}: {e}"]
    used = set(_prims(impl).values())
    groups = [g for g in summary.get("groups", []) if g.get("exists")]
    if used & {"spawn_group", "spawn_vehicle"} and not groups:
        issues.append("skill spawns forces but no group exists afterwards")
    if "add_waypoint" in used:
        bad = [g["key"] for g in groups if g.get("waypoints", 0) < 1]
        if bad:
            issues.append(f"groups without waypoints: {bad}")
    if "set_objective" in used:
        if not any(str(s[0]).split("/")[0] in {k for k, v in _prims(impl).items() if v == "set_objective"} and s[1]
                   for s in summary.get("steps", [])):
            issues.append("set_objective step did not complete")
    return issues
