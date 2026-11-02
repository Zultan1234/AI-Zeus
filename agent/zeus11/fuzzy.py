"""V011: no exact enemy numbers. HQ, Zeus and the locals talk like people who don't count heads:
"there are enemies nearby", "a few hostiles to the north", "a group in the village".

  - what the chat agents SEE: only enemies the player actually knows about, as buckets by direction
  - what the agents SAY: a code guard turns "6 enemies" into "a group of enemies" in every radio / Zeus / npc line
"""
from __future__ import annotations

import re

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
       "eleven": 11, "twelve": 12, "a dozen": 12, "dozen": 12}
NOUNS = (r"enemy\s+(?:soldiers?|troops|infantry|units?|men|fighters?)|armed\s+men|"
         r"enem(?:y|ies)|hostiles?|insurgents?|tangos?|contacts?|guards?|fighters?|opfor|bad\s+guys")
PLURAL = {"enemy": "enemies", "hostile": "hostiles", "insurgent": "insurgents", "tango": "tangos", "contact": "contacts",
          "guard": "guards", "fighter": "fighters"}
COUNT_RX = re.compile(r"\b(\d{1,3}|" + "|".join(sorted(NUM, key=len, reverse=True)) + r")\s*(?:x\s*)?(" + NOUNS + r")\b", re.I)
COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def bucket(n: int) -> str:
    if n <= 1:
        return "one"
    if n <= 3:
        return "a few"
    if n <= 8:
        return "a group of"
    return "a lot of"


def _plural(noun: str) -> str:
    low = noun.lower()
    for s, p in PLURAL.items():
        if low.endswith(s):
            return noun[: len(noun) - len(s)] + p
    return noun


def vague(text: str) -> str:
    """'6 enemies in the house' -> 'a group of enemies in the house'. Single ones stay 'an enemy'."""
    def rep(m):
        raw = m.group(1).lower()
        n = int(raw) if raw.isdigit() else NUM.get(raw, 2)
        noun = m.group(2)
        if n <= 1:
            return ("an " if noun[:1].lower() in "aeiou" else "a ") + noun
        return f"{bucket(n)} {_plural(noun)}"
    return COUNT_RX.sub(rep, str(text or ""))


def compass(b: float) -> str:
    return COMPASS[int(((float(b) % 360) + 22.5) // 45) % 8]


def enemies_seen(enemies) -> str:
    """AIZ5 context enemies [[dist, relDir, known, name], ...] -> what the player could know, without numbers.
    Unknown enemies are left out completely (Zeus doesn't leak them)."""
    known = [e for e in (enemies or []) if isinstance(e, (list, tuple)) and len(e) >= 3 and e[2]]
    if not known:
        return "none known"
    groups: dict = {}
    for e in known:
        d = e[1]
        key = d if isinstance(d, str) else compass(d)
        rng = "close" if e[0] < 100 else ("near" if e[0] < 300 else "further out")
        groups.setdefault((key, rng), 0)
        groups[(key, rng)] += 1
    parts = []
    for (dirn, rng), n in sorted(groups.items(), key=lambda kv: -kv[1]):
        who = "an enemy" if n == 1 else f"{bucket(n)} enemies"
        parts.append(f"{who} {rng}, {dirn}")
    return "; ".join(parts[:3])


RULE = ("NO EXACT ENEMY NUMBERS: never say how many enemies there are. Say 'enemies nearby', 'a few hostiles to the north', "
        "'a group in the village'. You only know about enemies the players have seen or the intel they found.")
