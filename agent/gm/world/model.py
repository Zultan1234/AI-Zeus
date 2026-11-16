"""The changes `World.apply()` accepts (V021 D3 §7).

A change is a small frozen dataclass. Each maps to exactly one journal kind (`.kind`) and carries the journal fields
(`.record()`). Changes that update the World also carry what to update. In WP0 the World still holds V020P's
picture (players, groups, events, chat, markers, tension, places, posts); the typed records of D3 §2 (Player,
Group, Entity, Place, Fact, ...) replace it in the packages that need them.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Change:
    """Base. `kind` is the journal kind this change writes."""

    @property
    def kind(self) -> str:                      # pragma: no cover - every subclass defines it
        raise NotImplementedError

    @property
    def mutates(self) -> bool:
        return True

    def record(self) -> dict:                   # pragma: no cover
        raise NotImplementedError


@dataclass(frozen=True)
class Record(Change):
    """A journal record that changes nothing in the World (decisions, alarms, model calls, ...)."""
    rec_kind: str
    data: dict = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return self.rec_kind

    @property
    def mutates(self) -> bool:
        return False

    def record(self) -> dict:
        return dict(self.data)


@dataclass(frozen=True)
class SituationSeen(Change):
    """An AIZP_SITUATION report: every player and every non-player group."""
    data: dict
    t: float

    kind = "situation"

    def record(self) -> dict:
        d = self.data or {}
        return {"sit_seq": d.get("seq"), "epoch": d.get("epoch"), "time": d.get("time"),
                "players": d.get("players") or [], "groups": d.get("groups") or []}


@dataclass(frozen=True)
class EventSeen(Change):
    event: str
    actor: str | None
    data: dict
    t: float

    kind = "event"

    def record(self) -> dict:
        return {"event": self.event, "actor": self.actor, "data": self.data}


@dataclass(frozen=True)
class ChatSeen(Change):
    obs: dict
    t: float

    kind = "chat"

    def record(self) -> dict:
        o = self.obs
        return {"who": o["who"], "text": o["text"], "channel": o["channel"], "is_player": o["is_player"]}


@dataclass(frozen=True)
class TensionSeen(Change):
    data: dict
    t: float

    kind = "tension"

    def record(self) -> dict:
        return {"data": self.data}


@dataclass(frozen=True)
class PlacesSeen(Change):
    places: list
    t: float

    kind = "places"

    def record(self) -> dict:
        return {"places": self.places}


@dataclass(frozen=True)
class MarkerSet(Change):
    """A host marker typed at the console (/fun, /funend, /boring, /good, /bad)."""
    marker: str
    text: str
    t: float
    phase: str | None

    kind = "host_marker"

    def record(self) -> dict:
        return {"t": self.t, "marker": self.marker, "text": self.text, "phase": self.phase}
