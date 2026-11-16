"""Validation of model answers (moved from V020P curator/mind.py, unchanged).

Any answer outside the schema becomes HOLD `mind_unavailable` (raised here as Unavailable). The JSON-schema files
and the semantic checks of D2 §11.3 replace these hand checks in WP7.
"""
from __future__ import annotations

VERBS = ("move_group", "rest_group", "release_intel", "speak", "spawn_vehicle", "set_posture", "patrol_route", "spawn_group",
         "qrf", "convoy", "mortar_team", "sniper_team", "vehicle_patrol", "road_ambush", "ied", "minefield", "hvt",
         "downed_aircraft", "set_environment", "player_state", "arsenal_box", "v020_order")
PLACED = ("mortar_team", "sniper_team", "vehicle_patrol", "road_ambush", "ied", "minefield", "hvt", "downed_aircraft")
TRIGGERS = ("quiet_for", "players_within", "players_heading_toward", "phase_is", "players_left")
ADDRESSEES = ("hq", "zeus", "teammates", "nobody")
RADIO = ("side", "command", "group")          # HQ answers only on radio channels; Zeus only in global


class Unavailable(Exception):
    pass


def _intent_ok(it) -> str:
    if not isinstance(it, dict):
        return "intent is not an object"
    if it.get("verb") not in VERBS:
        return f"unknown verb {it.get('verb')!r}"
    if it["verb"] in ("move_group", "rest_group") and not it.get("group"):
        return "move/rest without a group"
    if it["verb"] == "move_group" and not it.get("to"):
        return "move_group without a destination"
    if it["verb"] == "release_intel" and not it.get("fact"):
        return "release_intel without a fact"
    if it["verb"] in ("set_posture", "patrol_route") and not it.get("group"):
        return f"{it['verb']} without a group"
    if it["verb"] == "patrol_route" and not (isinstance(it.get("points"), list) and 2 <= len(it["points"]) <= 6):
        return "patrol_route needs 2 to 6 points"
    if it["verb"] in PLACED and not it.get("at"):
        return f"{it['verb']} needs a place ('at')"
    if it["verb"] in ("qrf", "convoy") and not (it.get("from") and it.get("to")):
        return f"{it['verb']} needs 'from' and 'to'"
    if it["verb"] == "v020_order" and not str(it.get("order") or "").strip():
        return "v020_order needs an order in words"
    if it["verb"] == "player_state" and it.get("action") not in ("heal", "revive", "stamina_off", "stamina_on"):
        return "player_state: heal, revive, stamina_off or stamina_on"
    if it["verb"] == "spawn_group" and (not it.get("at") or it.get("size") not in ("pair", "team", "squad")):
        return "spawn_group needs a place and a size (pair, team or squad)"
    try:
        int(it.get("rung") or 1)
    except (TypeError, ValueError):
        return "rung is not a number"
    return ""


def validate_final(obj) -> dict:
    """The model's final answer, checked against the schema. Raises Unavailable."""
    if not isinstance(obj, dict) or not isinstance(obj.get("final"), dict):
        raise Unavailable("no final object")
    f = obj["final"]
    dec = str(f.get("decision") or "").upper()
    if dec not in ("HOLD", "ACT"):
        raise Unavailable(f"decision {f.get('decision')!r}")
    intents = f.get("intents") or []
    prepared = f.get("prepared") or []
    if not isinstance(intents, list) or not isinstance(prepared, list):
        raise Unavailable("intents/prepared are not lists")
    if dec == "ACT" and not intents:
        raise Unavailable("ACT without intents")
    if len(intents) > 2 or len(prepared) > 2:
        raise Unavailable("more than two intents or prepared moves")
    for it in intents:
        why = _intent_ok(it)
        if why:
            raise Unavailable(why)
    for p in prepared:
        if not isinstance(p, dict) or _intent_ok(p.get("intent")) or \
                (p.get("trigger") or {}).get("type") not in TRIGGERS:
            raise Unavailable(f"bad prepared move {str(p)[:80]}")
    hold = f.get("hold") if isinstance(f.get("hold"), dict) else {}
    sd = f.get("standdown") if isinstance(f.get("standdown"), dict) else None
    return {"read": str(f.get("read") or "")[:300], "decision": dec, "hold": hold, "intents": intents,
            "prepared": prepared, "standdown": sd if sd and sd.get("declare") else None}


def clamp_addressee(interp: dict, channel: str) -> tuple[str, str]:
    """-> (addressee after the channel rules, note). HQ only on radio channels, Zeus only in global."""
    a = str(interp.get("addressee") or "nobody").lower()
    if a not in ADDRESSEES:
        return "nobody", f"unknown addressee {a!r}"
    if a == "hq" and channel not in RADIO:
        return "nobody", f"HQ only answers on radio channels, this was {channel}"
    if a == "zeus" and channel != "global":
        return "nobody", f"Zeus only answers in global chat, this was {channel}"
    return a, ""
