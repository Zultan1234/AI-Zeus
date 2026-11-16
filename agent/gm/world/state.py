"""World state: the single owner of truth (moved from V020P curator/world.py; V021 D3 §1 and §7).

What changed from V020P, and nothing else:
  * every change goes through `World.apply(change, by=component)`, which checks the emit map, writes the journal
    record FIRST and only then updates the World;
  * only the thread that built the World may change it; a frozen copy (for the model's thread) refuses changes;
  * components that only write records (control report, Desk, Mind, app) get a `recorder(component)` instead of the
    raw journal, so the emit map covers them too.
The picture itself (players, groups, events, chat, markers, tension, places, posts) and every view are V020P's.
"""
from __future__ import annotations

import copy
import threading
from collections import deque

from gm.world.model import (Change, ChatSeen, EventSeen, MarkerSet, PlacesSeen, Record, SituationSeen,
                            TensionSeen)
from gm.world.places import DIRS, TOWN_TYPES, bearing, dist, offset  # noqa: F401  (re-exported)

# ---- the emit map (D3 §7). A component may write only these journal kinds. ---------------------------------------
EMIT = {
    "sense": {"situation", "census", "tags", "event", "chat", "status", "gate_hb", "epoch"},
    "assess": {"assessment", "standdown", "arc", "expectation"},
    "desk": {"trigger", "decision", "intent", "prepared", "scheme", "request", "level", "host_marker"},
    "mind": {"mind_call", "interpret"},
    "act": {"action", "run", "probe", "envelope", "selftest", "fault"},
    "speak": {"speech_intent", "speech_dropped", "utterance", "knowledge"},
    "build": {"operation", "objective", "content", "population", "story", "campaign"},
    "control": {"control", "alarm", "mode"},
    "packs": {"pack"},
    "app": {"session_start", "session_end", "console", "snapshot"},
}
# Kinds V020P already writes that D3's table does not list, or that V020P writes from another component than D3
# names. They are allowed in WP0 so that behaviour stays V020P's, and each is retired by the package that rewrites
# its writer (see journal/BUILD_NOTES.md). Nothing may be added here without a note there.
TRANSITIONAL = {
    "sense": {"chat_ignored", "tension", "places"},
    "desk": {"decision_pending", "host_note"},
    "mind": {"model_call", "queries", "model_unavailable", "interpretation"},
    "control": {"component", "mission", "epoch", "status", "census", "census_note", "switches_line",
                "script_error"},
    "app": {"verdict", "final_report", "lock_refused"},
}


def allowed(component: str, kind: str) -> bool:
    return kind in EMIT.get(component, set()) or kind in TRANSITIONAL.get(component, set())


class EmitError(PermissionError):
    """A component tried to write a journal kind it does not own, or to change a frozen World."""


class Recorder:
    """What a record-only component holds instead of the journal: `write(kind, **data)` goes through apply()."""

    def __init__(self, world: "World", component: str):
        self._world, self.component = world, component

    def write(self, kind: str, **data):
        return self._world.apply(Record(kind, data), by=self.component)

    @property
    def path(self):
        return getattr(self._world.journal, "path", None)


class World:
    def __init__(self, journal=None):
        self.journal = journal                   # gm.core.journal.Journal, or None (unit tests)
        self._owner = threading.get_ident()
        self._frozen = False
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

    # ------------------------------------------------------------------ the one way in
    def apply(self, change: Change, by: str):
        """Journal the change, then apply it. Raises EmitError when `by` may not write this kind, or when the change
        would modify a frozen copy or come from another thread than the World's owner."""
        if not isinstance(change, Change):
            raise TypeError(f"not a Change: {change!r}")
        if not allowed(by, change.kind):
            raise EmitError(f"component {by!r} may not write {change.kind!r}")
        if change.mutates:
            if self._frozen:
                raise EmitError("this is a frozen copy of the World; it cannot be changed")
            if threading.get_ident() != self._owner:
                raise EmitError("only the thread that owns the World may change it")
        rec = None
        if self.journal is not None:
            rec = self.journal.write(change.kind, **change.record())
        self._mutate(change)
        return rec

    def apply_record(self, kind: str, by: str, **data):
        """A record-only change (decisions, alarms, model calls...): checked against the emit map and journaled."""
        return self.apply(Record(kind, data), by=by)

    def recorder(self, component: str) -> Recorder:
        return Recorder(self, component)

    def frozen_copy(self) -> "World":
        return copy.deepcopy(self)

    def __deepcopy__(self, memo):
        new = World.__new__(World)
        memo[id(self)] = new
        for k, v in self.__dict__.items():
            new.__dict__[k] = None if k == "journal" else copy.deepcopy(v, memo)
        new._frozen = True
        return new

    def _mutate(self, ch: Change):
        if isinstance(ch, Record):
            return
        now = ch.t
        if isinstance(ch, SituationSeen):
            d = ch.data or {}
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
        elif isinstance(ch, EventSeen):
            self.events.append((now, ch.event, ch.data or {}))
        elif isinstance(ch, ChatSeen):
            self.chat.append((now, ch.obs))
        elif isinstance(ch, TensionSeen):
            self.tension = ch.data or {}
        elif isinstance(ch, PlacesSeen):
            self.places = [p for p in ch.places or [] if p.get("type") in TOWN_TYPES and p.get("pos")]
        elif isinstance(ch, MarkerSet):
            self.markers.append((now, ch.marker, ch.text))
        else:                                                    # pragma: no cover
            raise TypeError(f"unknown change {type(ch).__name__}")

    # ------------------------------------------------------------------ input (V020P's entry points, now via apply)
    def observe(self, obs: dict, now: float, by: str = "sense"):
        ch = change_for(obs, now)
        if ch is not None:
            self.apply(ch, by=by)

    def reset_for_epoch(self, epoch):
        self.epoch = epoch
        self.posts = {}
        self.events.clear()
        self.signals.clear()

    def mark(self, now: float, kind: str, text: str = "", phase=None, by: str = "desk"):
        self.apply(MarkerSet(kind, text, now, phase), by=by)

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


def change_for(obs: dict, now: float):
    """The World change for one observation, or None when the World does not keep it."""
    ty = obs.get("type")
    if ty == "situation":
        return SituationSeen(obs.get("data") or {}, now)
    if ty == "event":
        return EventSeen(obs.get("event"), obs.get("actor"), obs.get("data") or {}, now)
    if ty == "chat":
        return ChatSeen(obs, now)
    if ty == "tension":
        return TensionSeen(obs.get("data") or {}, now)
    if ty == "places":
        return PlacesSeen(obs.get("places") or [], now)
    return None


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
