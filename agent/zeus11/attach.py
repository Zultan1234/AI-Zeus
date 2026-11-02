"""V011 attach anything: any object OR vehicle onto / under / behind a vehicle, also upside down or on its side
("put the quad upside down on the truck"). Who may lift what is CODE, by mass, people and equipment:

    <= 150 kg     one person
    <= 400 kg     two people
    <= 1500 kg    four people, or a truck / repair vehicle close by
    <= 12000 kg   a repair (crane) vehicle close by, or a helicopter to sling it
    >  12000 kg   impossible
"""
from __future__ import annotations

import re

BANDS = [(150, 1), (400, 2), (1500, 4)]
MAX_MASS = 12000
ORIENT_RX = [("upside_down", re.compile(r"upside[\s-]?down|flipped|on (?:its|it's|the) (?:roof|back)|inverted|belly up", re.I)),
             ("sideways", re.compile(r"sideways|on (?:its|it's|the) side|tilted", re.I))]
WHERE_RX = [("under", re.compile(r"\b(?:under(?:neath)?|sling|below|hang)\b", re.I)),
            ("back", re.compile(r"\b(?:behind|on the back|tow|at the back|rear)\b", re.I)),
            ("top", re.compile(r"\b(?:on top|onto|on the roof|on the bed|in the back|load bed)\b", re.I))]
KIND_WORDS = {"helicopter": ("heli", "helicopter", "chopper", "bird", "ghosthawk", "hummingbird", "huron", "taru", "mohawk", "orca"),
              "truck": ("truck", "hemtt", "zamak", "tempest", "lorry"),
              "car": ("car", "offroad", "pickup", "jeep", "suv", "hatchback", "van", "mrap", "hunter", "ifrit", "strider", "quad", "kart"),
              "boat": ("boat", "rhib", "speedboat"), "tank": ("tank", "apc", "ifv", "marshall", "gorgon", "slammer"),
              "static": ("mortar", "hmg", "gun", "launcher", "static")}
PREPS = r"(?:on|onto|to|under|underneath|behind|into|in|below|beneath)"


def orient_of(text: str) -> str:
    for name, rx in ORIENT_RX:
        if rx.search(text or ""):
            return name
    return "normal"


def where_of(text: str) -> str:
    for name, rx in WHERE_RX:
        if rx.search(text or ""):
            return name
    return ""


CRATE_WORDS = ("box", "boxes", "crate", "crates", "case", "wooden", "ammo", "supplies", "supply", "chest")


def _matches(word: str, ent: dict) -> bool:
    w = word.lower().strip()
    if not w or len(w) < 3:
        return False
    name, kind = str(ent.get("name", "")).lower(), str(ent.get("kind", "")).lower()
    if w in CRATE_WORDS:                 # V012: "wooden box" / "crate" = any crate-like object (V011: "Which one? Engine Crane")
        return kind == "crate" or any(x in name for x in ("box", "crate", "case", "ammo", "supply"))
    if w in name or (kind and w.startswith(kind[:4])):
        return True
    return any(w.startswith(x) or x.startswith(w) for x in KIND_WORDS.get(kind, ()))


def resolve(text: str, facts: dict, obj_hint: str | None = None) -> tuple[dict | None, dict | None, str]:
    """-> (object, carrier, note). Carrier = the thing after on/onto/under/behind; object = what else is named.
    Falls back to: carrier = the player's own vehicle or the nearest vehicle; object = the only nearby object."""
    vehicles = [dict(v, _veh=True) for v in facts.get("vehicles") or []]
    objects = [dict(o, _veh=False) for o in facts.get("objects") or [] if o.get("kind") not in ("mine", "terminal")]
    every = sorted(vehicles + objects, key=lambda e: e.get("dist", 999))
    t = str(text or "").lower()
    carrier, obj = None, None
    m = list(re.finditer(PREPS + r"\s+(?:the|my|our|a|an|that|this|his)?\s*([\w-]+)", t))
    if m:
        cw = m[-1].group(1)
        carrier = next((v for v in vehicles if _matches(cw, v)), None)
        head = t[: m[-1].start()]
    else:
        head = t
    words = [w for w in re.findall(r"[a-z][\w-]+", head) if w not in ("attach", "the", "put", "load", "mount", "strap", "lash", "tie",
                                                                        "upside", "down", "sideways", "and", "it", "this", "that")]
    if obj_hint:
        obj = next((e for e in every if e.get("key") == obj_hint), None)
    if obj is None:
        for w in words:
            obj = next((e for e in every if e is not carrier and _matches(w, e)), None)
            if obj:
                break
    if carrier is None:
        carrier = next((v for v in vehicles if v.get("mine") and v is not obj), None) or \
            next((v for v in vehicles if v is not obj and v.get("kind") != "static"), None)
    if obj is None:
        cand = [o for o in objects if o.get("dist", 99) <= 8]
        if len(cand) == 1:
            obj = cand[0]
        elif len(cand) > 1:
            return None, carrier, "WHICH_OBJECT: " + ", ".join(o.get("name", "?") for o in cand[:4])
    if obj is None:
        return None, carrier, "NO_OBJECT_NEARBY"
    if carrier is None:
        return obj, None, "NO_VEHICLE_NEARBY"
    if obj.get("key") == carrier.get("key"):
        return obj, None, "NO_VEHICLE_NEARBY"
    return obj, carrier, ""


def decide(mass: float, people: int, carrier_kind: str, lifting_kinds: set, repair_near: bool) -> tuple[bool, str]:
    """Pure (tested). -> (ok, code). lifting_kinds = kinds of vehicles close by (truck...), repair_near = a repair vehicle."""
    mass = float(mass or 0)
    if mass > MAX_MASS:
        return False, "IMPOSSIBLE"
    for limit, need in BANDS:
        if mass <= limit:
            if people >= need:
                return True, "OK"
            if limit == 1500 and ("truck" in lifting_kinds or repair_near or carrier_kind in ("truck", "helicopter")):
                return True, "OK"
            return False, f"NEED_PEOPLE:{need}"
    if repair_near or carrier_kind == "helicopter":
        return True, "OK"
    return False, "NEED_CRANE"


REPLIES = {
    "IMPOSSIBLE": "Nobody is lifting that. Not with anything you have here.",
    "NEED_CRANE": "Far too heavy for hands. You need a repair truck (crane) here, or a helicopter to sling it.",
    "NEED_PEOPLE": "Too heavy for {have} - you need {need} people on it (or a truck to help).",
    "NO_OBJECT_NEARBY": "There's nothing here you could attach.",
    "NO_VEHICLE_NEARBY": "No vehicle close enough to put it on.",
    "OBJECT_TOO_FAR": "It's too far away - get closer first.",
    "PLAYERS_INSIDE": "Someone is still inside it - get them out first.",
}


def reply(code: str, people: int = 1) -> str:
    base, _, arg = code.partition(":")
    if base == "WHICH_OBJECT":
        return f"Which one? I see {arg.strip()}."
    if base == "NEED_PEOPLE":
        return REPLIES["NEED_PEOPLE"].format(have="one person" if people <= 1 else f"{people} of you", need=arg)
    return REPLIES.get(base, f"It doesn't work out ({code}).")
