"""The brief Deliberate reads (handoff 5.3), the five read-only queries it may ask, and the translation of its intents
back into positions. Positions never appear in a prompt: places are named ("600 m W of Kalithea") and groups have
handles (E1..E4). Python resolves them; the model only ever sees words and distances.

Everything here READS the world state. Nothing can send.
"""
from __future__ import annotations

from curator.world import DIRS, World, bearing, dist, offset

FOOT_MS, VEH_MS, PATH_FACTOR = 1.3, 8.0, 1.3
VISIBLE_M = 700


def strength(g: dict) -> str:
    n = int(g.get("alive") or 0)
    return "1-2" if n <= 2 else "3-5" if n <= 5 else "6-9" if n <= 9 else "10+"


def kind(g: dict) -> str:
    return f"vehicle ({g.get('veh')})" if g.get("veh") else "infantry"


def group_line(g: dict, w: World) -> dict:
    c = w.players_centre()
    d = round(dist(c, g.get("pos"))) if c else None
    moving = "patrolling" if (g.get("wps") or 0) > 2 else "holding"
    return {"handle": g.get("name") or g.get("id"), "kind": kind(g), "strength": strength(g),
            "from_players": f"{d} m {bearing(c, g['pos'])}" if c and g.get("pos") else "unknown",
            "where": w.describe(g.get("pos")),
            "state": f"{str(g.get('beh', '')).lower()} / {moving} / combat mode {g.get('cm', '?')}",
            "it_knows_about_players": g.get("knows"), "players_have_seen_it": (g.get("seen") or 0) >= 1.0}


def resolve_dest(intent: dict, w: World):
    """-> (position or None, explanation). Uses `to` (players | group handle | place name) and an optional
    `offset` {"m": metres, "dir": N..NW | toward_players | away_from_players}."""
    if intent.get("verb") == "rest_group":
        g = w.group(intent.get("group"))
        post = w.posts.get(g.get("id")) if g else None
        return (post, "its original post") if post else (None, "no recorded post for that group")
    base = w.resolve(intent.get("to"))
    if base is None:
        return None, f"unknown destination {intent.get('to')!r}"
    off = intent.get("offset") or {}
    m = float(off.get("m") or 0)
    if m:
        direction = str(off.get("dir") or "").upper()
        c = w.players_centre()
        if direction in ("TOWARD_PLAYERS", "AWAY_FROM_PLAYERS") and c:
            b = bearing(base, c)
            direction = b if direction == "TOWARD_PLAYERS" else DIRS[(DIRS.index(b) + 4) % 8]
        if direction not in DIRS:
            return None, f"unknown offset direction {off.get('dir')!r}"
        base = offset(base, m, direction)
    return base, w.describe(base)


def toward_players(intent: dict, w: World) -> bool:
    """Does this order bring the group closer to the players? (veto 1 in recovery)"""
    g = w.group(intent.get("group"))
    dest, _ = resolve_dest(intent, w)
    c = w.players_centre()
    if not g or dest is None or c is None:
        return False
    return dist(dest, c) < dist(g.get("pos"), c) - 50


class Queries:
    """The five read-only queries (handoff 5.3), answered from Python state only."""

    def __init__(self, w: World, desk, asmt: dict, now: float):
        self.w, self.desk, self.asmt, self.now = w, desk, asmt, now

    def answer(self, q: dict) -> dict:
        kind_ = str(q.get("q") or "").lower()
        try:
            if kind_ == "groups":
                return self.groups(q)
            if kind_ == "around":
                return self.around(q)
            if kind_ == "travel_time":
                return self.travel_time(q)
            if kind_ == "visible":
                return self.visible(q)
            if kind_ == "check":
                return self.check(q)
        except (TypeError, ValueError, KeyError) as e:
            return {"q": kind_, "error": f"bad query: {e}"}
        return {"q": kind_, "error": "unknown query; use groups, around, travel_time, visible or check"}

    def groups(self, q):
        near = self.w.resolve(q.get("near") or "players")
        within = float(q.get("within_m") or 100000)
        out = [group_line(g, self.w) for g in self.w.enemies()
               if near is None or dist(near, g.get("pos")) <= within]
        return {"q": "groups", "groups": out}

    def around(self, q):
        c = self.w.resolve(q.get("of") or "players")
        r = float(q.get("radius_m") or 1000)
        if c is None:
            return {"q": "around", "error": f"unknown {q.get('of')!r}"}
        places = [f"{p['name']} ({round(dist(c, p['pos']))} m {bearing(c, p['pos'])})" for p in self.w.places
                  if dist(c, p["pos"]) <= r]
        groups = [f"{g.get('name') or g.get('id')} ({round(dist(c, g['pos']))} m {bearing(c, g['pos'])})"
                  for g in self.w.enemies() if dist(c, g.get("pos")) <= r]
        players = [f"{p.get('name')} ({round(dist(c, p['pos']))} m {bearing(c, p['pos'])})"
                   for p in self.w.alive_players() if dist(c, p["pos"]) <= r]
        return {"q": "around", "of": q.get("of") or "players", "places": places, "enemy_groups": groups,
                "players": players}

    def travel_time(self, q):
        g = self.w.group(q.get("group"))
        to = self.w.resolve(q.get("to") or "players")
        if not g or to is None:
            return {"q": "travel_time", "error": "unknown group or destination"}
        speed = VEH_MS if g.get("veh") else FOOT_MS
        secs = dist(g["pos"], to) * PATH_FACTOR / speed
        return {"q": "travel_time", "group": q.get("group"), "to": q.get("to") or "players",
                "estimate_s": round(secs), "basis": f"straight line x{PATH_FACTOR}, {'vehicle' if g.get('veh') else 'on foot'}"}

    def visible(self, q):
        pos = self.w.resolve(q.get("place"))
        if pos is None:
            return {"q": "visible", "error": f"unknown place {q.get('place')!r}"}
        ds = [dist(p["pos"], pos) for p in self.w.alive_players()]
        nearest = round(min(ds)) if ds else None
        return {"q": "visible", "place": q.get("place"), "nearest_player_m": nearest,
                "possibly_in_view": nearest is not None and nearest <= VISIBLE_M,
                "basis": "distance only; no line-of-sight data"}

    def check(self, q):
        intent = dict(q.get("intent") or {})
        dest, where = resolve_dest(intent, self.w) if intent.get("verb") in ("move_group", "rest_group") else (None, "")
        intent["toward_players"] = toward_players(intent, self.w)
        if dest is not None:
            intent["pos"] = dest
        vetoes = self.desk.check(intent, self.asmt, self.w, self.now)
        return {"q": "check", "allowed": not vetoes, "vetoes": vetoes, "destination": where or None,
                "note": "check executes nothing"}


def intel_sources(cfg: dict, w: World) -> list:
    """Which sources HQ intel may come from right now (owner, 2026-11-15)."""
    op = (cfg.get("operation") or {}).get("intel") or {}
    if not op.get("enabled", True):
        return []
    src = [str(s) for s in op.get("sources") or []]
    if op.get("no_drone_reports_when_players_have_drones", True) and w.players_with_drones():
        src = [s for s in src if s != "drone"]
    return src


def recent_events(w: World, now: float, window_s: float = 600) -> list:
    """Deaths and destroyed vehicles in the last 10 minutes, in words."""
    out = []
    for t, ty, d in w.events_since(now - window_s, ("killed",)):
        what = "destroyed" if d.get("kind") != "man" else "killed"
        by = f" by {d.get('by')}" if d.get("by") else ""
        out.append(f"{d.get('name')} ({d.get('side') or '?'}) {what}{by}, {w.describe(d.get('pos'))}, "
                   f"{round(now - t)} s ago" + (" (empty vehicle)" if d.get("empty") else ""))
    return out[-8:]


def build_brief(w: World, asmt: dict, desk, standing: str, now: float) -> dict:
    """The compact brief for one Deliberate call (handoff 5.3)."""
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
