"""Party profile and operation style (V021 D2 §4.3). In WP0: the allowed intel sources, moved unchanged from V020P
curator/brief.py. The derived `hq_help` and the per-hour intel budget are added in WP7."""
from __future__ import annotations


def intel_sources(cfg: dict, w) -> list:
    """Which sources HQ intel may come from right now (owner, 2026-11-15): no drone reports while a player flies a
    drone of his own; the other sources still apply."""
    op = (cfg.get("operation") or {}).get("intel") or {}
    if not op.get("enabled", True):
        return []
    src = [str(s) for s in op.get("sources") or []]
    if op.get("no_drone_reports_when_players_have_drones", True) and w.players_with_drones():
        src = [s for s in src if s != "drone"]
    return src
