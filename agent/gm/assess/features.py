"""Features of the players' situation (moved from V020P curator/assess.py, unchanged).

The full feature list of D2 §3.1 (per player group) is built in WP7.
"""
from __future__ import annotations

from gm.world.places import dist


def compute(w, now: float, a: dict, base_cfg: dict, players: list, names: set, enemies: list) -> dict:
    """Speeds, base, casualties, hits, free shots, nearest enemy, dispersion."""
    speeds = [p.get("speed") or 0 for p in players]
    mean_speed = round(sum(speeds) / len(speeds), 1) if speeds else 0.0
    base, radius = base_cfg["pos"], base_cfg["radius_m"]
    dists_base = [dist(p["pos"], base) for p in players]
    # at base means standing about there, not flying over it (found in game 2026-11-15: a helicopter at 200 km/h)
    at_base = bool(players) and all(d <= radius for d in dists_base) and \
        all((p.get("speed") or 0) <= 30 and not p.get("air") for p in players)
    near_edge = any(0.8 * radius <= d <= 1.2 * radius for d in dists_base)
    cas = [e for e in w.events_since(now - 300, ("killed",)) if str(e[2].get("name")) in names]
    hits = w.events_since(now - 300, ("player_hit",))
    shots_free = 0
    for t, ty, d in w.events_since(now - 60, ("shots",)):
        shooter = next((p for p in players if p.get("name") == d.get("player")), None)
        if shooter and not any(dist(shooter["pos"], g.get("pos")) <= a["hostile_near_m"] for g in enemies):
            shots_free += int(d.get("shots") or 1)
    nearest = None
    for p in players:
        ne = w.nearest_enemy(p["pos"])
        if ne and (nearest is None or ne[0] < nearest[0]):
            nearest = (round(ne[0]), ne[1].get("name") or ne[1].get("id"))
    disp = 0
    for i, p in enumerate(players):
        for q in players[i + 1:]:
            disp = max(disp, round(dist(p["pos"], q["pos"])))
    return {"mean_speed": mean_speed, "at_base": at_base, "near_edge": near_edge, "cas": cas, "hits": hits,
            "shots_free": shots_free, "nearest": nearest, "disp": disp}
