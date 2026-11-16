"""Places and positions in words (moved from V020P curator/world.py, unchanged).

Positions never appear in a prompt or a line; they are described relative to named places ("600 m W of Kalithea").
"""
from __future__ import annotations

import math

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
