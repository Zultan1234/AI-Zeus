"""Mission events (AIZ5_EVT): kills, hits, shots, plays and the rest (moved from V020P curator/sensing.py, unchanged).

An event that shows an always-running mission system acted on its own (not because a command asked) carries an
`actor`, which the control report turns into a NOT ISOLATED row.
"""
from __future__ import annotations

ACTOR_EVENTS = {"unit_fixed": "unit check loop (AIZ15_fnc_checkLoop)", "life": "town life loop (aizeus13_life)"}


def event_observation(data: dict) -> dict:
    ty = str(data.get("type", ""))
    d = data.get("data") if isinstance(data.get("data"), dict) else {}
    obs = {"type": "event", "event": ty, "data": d}
    if ty == "play" and d.get("play") == "dig_in":
        obs["actor"] = "dig-in loop (AIZ13_fnc_digInTick)"
    elif ty == "play":
        obs["actor"] = "play tick (AIZ12_fnc_playTick)"
    elif ty in ACTOR_EVENTS:
        obs["actor"] = ACTOR_EVENTS[ty]
    elif ty in ("transport", "support", "action_result", "mortar_warning", "wave_warning", "defend_result"):
        obs["actor"] = f"command-driven '{ty}' (something sent a command)"
    return obs
