"""The five read-only queries Deliberate may ask (moved from V020P curator/brief.py, unchanged).

Answered from Python state only. Nothing here can send; no query reaches the mission in WP0. The queries of
D2 §11.4 that need the mission (`visible` with line of sight, `around` with places_near) arrive with WP1's link.
"""
from __future__ import annotations

from gm.act.resolve import resolve_dest, toward_players
from gm.mind.brief import FOOT_MS, PATH_FACTOR, VEH_MS, VISIBLE_M, group_line
from gm.world.places import bearing, dist


class Queries:
    def __init__(self, w, desk, asmt: dict, now: float):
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
