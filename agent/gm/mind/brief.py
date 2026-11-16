"""The brief Deliberate reads (moved from V020P curator/brief.py, unchanged in content).

Positions never appear in a prompt: places are named ("600 m W of Kalithea") and groups have handles (E1..E4).
Everything here READS the world state. Nothing can send. The JSON brief of D2 §11.2 replaces this one in WP7.
"""
from __future__ import annotations

from gm.assess.profile import intel_sources
from gm.world.places import bearing, dist

FOOT_MS, VEH_MS, PATH_FACTOR = 1.3, 8.0, 1.3
VISIBLE_M = 700


def strength(g: dict) -> str:
    n = int(g.get("alive") or 0)
    return "1-2" if n <= 2 else "3-5" if n <= 5 else "6-9" if n <= 9 else "10+"


def kind(g: dict) -> str:
    return f"vehicle ({g.get('veh')})" if g.get("veh") else "infantry"


def group_line(g: dict, w) -> dict:
    c = w.players_centre()
    d = round(dist(c, g.get("pos"))) if c else None
    moving = "patrolling" if (g.get("wps") or 0) > 2 else "holding"
    return {"handle": g.get("name") or g.get("id"), "kind": kind(g), "strength": strength(g),
            "from_players": f"{d} m {bearing(c, g['pos'])}" if c and g.get("pos") else "unknown",
            "where": w.describe(g.get("pos")),
            "state": f"{str(g.get('beh', '')).lower()} / {moving} / combat mode {g.get('cm', '?')}",
            "it_knows_about_players": g.get("knows"), "players_have_seen_it": (g.get("seen") or 0) >= 1.0}


def recent_events(w, now: float, window_s: float = 600) -> list:
    """Deaths and destroyed vehicles in the last 10 minutes, in words."""
    out = []
    for t, ty, d in w.events_since(now - window_s, ("killed",)):
        what = "destroyed" if d.get("kind") != "man" else "killed"
        by = f" by {d.get('by')}" if d.get("by") else ""
        out.append(f"{d.get('name')} ({d.get('side') or '?'}) {what}{by}, {w.describe(d.get('pos'))}, "
                   f"{round(now - t)} s ago" + (" (empty vehicle)" if d.get("empty") else ""))
    return out[-8:]


def build_brief(w, asmt: dict, desk, standing: str, now: float) -> dict:
    """The compact brief for one Deliberate call."""
    f = asmt["features"]
    c = w.players_centre()
    players = [{"name": p.get("name"), "in": p.get("vehicle") or "on foot", "speed_kmh": p.get("speed"),
                "where": w.describe(p.get("pos")), "role": p.get("role") or p.get("type") or "unknown",
                "has_drone": p.get("drone") is True} for p in w.alive_players()]
    chat = [{"who": c.get("who"), "channel": c.get("channel"), "text": str(c.get("text") or "")[:160],
             "ago_s": round(now - t)} for t, c in list(w.chat)[-8:] if c.get("is_player") and now - t <= 900]
    shadow = bool(getattr(desk, "shadow", True))
    recent = [{"id": d["id"], "trigger": d["trigger"], "outcome": d.get("outcome"), "reason": d.get("reason"),
               "ago_s": round(now - d["t"]), "carried_out": False if shadow else d.get("carried_out")}
              for d in desk.decisions[-5:]]
    return {
        "mode": ("SHADOW: nothing decided so far was carried out in the game. No vehicle was spawned, no message "
                 "was sent, no group was moved. Judge the players only by what they are doing."
                 if shadow else "LIVE"),
        "phase": asmt["phase"], "phase_belief": asmt["belief"],
        "features": {"quiet_for_s": f["since_event_s"], "in_contact": f["in_contact"],
                     "player_casualties_5min": f["casualties_5min"], "hits_5min": f["hits_5min"],
                     "mean_speed_kmh": f["mean_speed_kmh"], "players_in_vehicles": f["in_vehicle"],
                     "players": f["players"], "shots_with_no_enemy_near_60s": f["shots_no_hostile_60s"],
                     "players_spread_m": f["dispersion_m"], "players_at_base": f["at_base"],
                     "drought": asmt.get("drought")},
        "stand_down": (asmt.get("standdown") or {}).get("source"),
        "players": players,
        "players_where": w.describe(c) if c else "unknown",
        "enemy_groups": [group_line(g, w) for g in w.enemies()],
        "hq_knows": standing,
        "open_actions": [], "prepared_moves": [{"intent": p["intent"], "trigger": p["trigger"],
                                                "expires_in_s": round(p["expires"] - now)} for p in desk.prepared],
        "vetoes_now": desk.active_vetoes(asmt, now),
        "recent_decisions": recent,
        "recent_player_chat": chat,
        "recent_events": recent_events(w, now),
        "operation_style": (getattr(desk, "cfg", None) or {}).get("operation", {}).get("style", "relaxed"),
        "intel_sources_allowed": intel_sources(getattr(desk, "cfg", None) or {}, w),
        "last_read": desk.last_read,
    }
