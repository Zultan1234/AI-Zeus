"""World state (handoff 4, "State and journal"): the latest picture of players and groups, recent events and chat.
It only stores what Sensing observed; it decides nothing."""
from __future__ import annotations

import math
from collections import deque


DIRS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
TOWN_TYPES = ("NameCityCapital", "NameCity", "NameVillage", "NameLocal")


def bearing(frm, to) -> str:
    try:
        b = (math.degrees(math.atan2(to[0] - frm[0], to[1] - frm[1])) + 360) % 360
    except (TypeError, IndexError):
        return "?"
    return DIRS[int((b + 22.5) // 45) % 8]


def offset(pos, metres: float, direction: str):
    """A point `metres` from pos toward a compass direction (N, NE, ...)."""
    i = DIRS.index(direction.upper())
    a = math.radians(i * 45)
    return [round(pos[0] + metres * math.sin(a)), round(pos[1] + metres * math.cos(a))]


def dist(a, b) -> float:
    try:
        return math.dist(a[:2], b[:2])
    except (TypeError, ValueError):
        return float("inf")


class World:
    def __init__(self):
        self.players: list = []          # from AIZP_SITUATION
        self.groups: list = []
        self.sit_t = 0.0
        self.sit_seq = None
        self.epoch = None
        self.events: deque = deque(maxlen=400)   # (t, type, data)
        self.chat: deque = deque(maxlen=60)
        self.markers: list = []                  # (t, kind, text)
        self.tension: dict = {}
        self.signals: deque = deque(maxlen=60)   # (t, text) stunt signs, from each situation report
        self.places: list = []                   # named places of the map (AIZEUS_WORLD, once per mission start)
        self.posts: dict = {}                    # group id -> where it was first seen (its post, for rest_group)

    # ------------------------------------------------------------------ input
    def observe(self, obs: dict, now: float):
        ty = obs.get("type")
        if ty == "situation":
            d = obs.get("data") or {}
            if d.get("epoch") and d.get("epoch") != self.epoch:
                self.reset_for_epoch(d.get("epoch"))
            self.players = [p for p in d.get("players") or [] if isinstance(p, dict)]
            self.groups = [g for g in d.get("groups") or [] if isinstance(g, dict)]
            for g in self.groups:
                if g.get("id") and g.get("pos"):
                    self.posts.setdefault(g["id"], g["pos"])
            self.sit_t, self.sit_seq = now, d.get("seq")
            for p in self.players:
                sign = stunt_sign(p)
                if sign:
                    self.signals.append((now, f"{p.get('name')}: {sign}"))
        elif ty == "event":
            self.events.append((now, obs.get("event"), obs.get("data") or {}))
        elif ty == "chat":
            self.chat.append((now, obs))
        elif ty == "tension":
            self.tension = obs.get("data") or {}
        elif ty == "places":
            self.places = [p for p in obs.get("places") or [] if p.get("type") in TOWN_TYPES and p.get("pos")]

    def reset_for_epoch(self, epoch):
        self.epoch = epoch
        self.posts = {}
        self.events.clear()
        self.signals.clear()

    def mark(self, now: float, kind: str, text: str = ""):
        self.markers.append((now, kind, text))

    # ------------------------------------------------------------------ views
    def alive_players(self) -> list:
        return [p for p in self.players if p.get("alive", True) and p.get("pos")]

    def player_names(self) -> set:
        return {str(p.get("name")) for p in self.players}

    def enemies(self) -> list:
        """Hostile groups: every non-player, non-civilian group on another side than the players."""
        sides = {p.get("side") for p in self.players if p.get("side")}
        return [g for g in self.groups if g.get("alive") and g.get("side") not in sides | {"CIV"}]

    def nearest_enemy(self, pos):
        best = None
        for g in self.enemies():
            d = dist(pos, g.get("pos"))
            if best is None or d < best[0]:
                best = (d, g)
        return best

    def players_centre(self):
        ps = self.alive_players()
        if not ps:
            return None
        return [round(sum(p["pos"][0] for p in ps) / len(ps)), round(sum(p["pos"][1] for p in ps) / len(ps))]

    def nearest_place(self, pos):
        best = None
        for p in self.places:
            d = dist(pos, p["pos"])
            if best is None or d < best[0]:
                best = (d, p)
        return best

    def describe(self, pos) -> str:
        """A position in words, never as coordinates: "600 m W of Kalithea", "in Telos"."""
        np_ = self.nearest_place(pos) if pos else None
        if not np_:
            return "somewhere (no named places known yet)"
        d, p = np_
        if d < 250:
            return f"in {p['name']}"
        return f"{round(d / 100) * 100:.0f} m {bearing(p['pos'], pos)} of {p['name']}"

    def group(self, handle):
        h = str(handle or "").strip().lower()
        return next((g for g in self.groups if h and h in (str(g.get("name", "")).lower(), str(g.get("id", "")).lower())), None)

    def resolve(self, target):
        """'players', a group handle (E2) or a place name (Kalithea) -> a position, or None."""
        t = str(target or "").strip().lower()
        if t in ("players", "the players", "player"):
            return self.players_centre()
        g = self.group(t)
        if g:
            return g.get("pos")
        p = next((p for p in self.places if p["name"].lower() == t), None)
        return p["pos"] if p else None

    def players_with_drones(self) -> list:
        return [str(p.get("name")) for p in self.alive_players() if p.get("drone") is True]

    def events_since(self, t0: float, types=None) -> list:
        return [e for e in self.events if e[0] >= t0 and (types is None or e[1] in types)]


def stunt_sign(p: dict) -> str:
    """Signs that players are playing with a vehicle rather than travelling (S5: no direct stunt field exists;
    airborne and not-upright are the best the telemetry offers)."""
    if not p.get("vehicle"):
        return ""
    if p.get("vkind") in ("air", "ship"):
        return ""                      # flying a helicopter is travel, not a stunt (found in game 2026-11-15)
    if p.get("air") is True:
        return f"airborne in {p.get('vehicle')} at {p.get('speed')} km/h"
    up = p.get("upright")
    if isinstance(up, (int, float)) and up < 0.5:
        return f"{p.get('vehicle')} not upright ({up})"
    return ""
