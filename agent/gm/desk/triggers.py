"""Triggers (moved from V020P curator/desk.py, unchanged): what makes the Desk decide now.

no_data, standdown_start / standdown_end, drought, urgent_casualties, checkin_after_contact, checkin.
Addressed chat and requests arrive through desk.on_interpretation; prepared moves through prepared.tick.
"""
from __future__ import annotations

from gm.desk import schedule


def collect(desk, asmt: dict, w, now: float) -> list:
    phase = asmt["phase"]
    triggers = []
    c = w.players_centre()
    if c:
        desk.centres = [x for x in desk.centres if now - x[0] <= 90] + [(now, c)]
    if phase != desk.last_phase:
        if phase == "unknown" and desk.last_phase not in (None, "unknown"):
            triggers.append("no_data")             # Zeus lost sight of the game: record it once
        schedule.on_phase(desk, phase, now)
        desk.last_phase = phase
    sd = asmt.get("standdown")
    if bool(sd) != bool(desk.last_standdown):
        triggers.append("standdown_start" if sd else "standdown_end")
        desk.last_standdown = sd
    if asmt.get("drought") and not desk.last_drought:
        triggers.append("drought")
    desk.last_drought = bool(asmt.get("drought"))
    if asmt["features"]["casualties_5min"] >= desk.d["urgent_casualties"]:
        cas_recent = [e for e in w.events_since(now - desk.d["urgent_window_s"], ("killed",))
                      if str(e[2].get("name")) in w.player_names()]
        if len(cas_recent) >= desk.d["urgent_casualties"] and now - desk.urgent_seen > desk.d["urgent_window_s"]:
            triggers.append("urgent_casualties")
            desk.urgent_seen = now
    t = schedule.due(desk, phase, now)
    if t:
        triggers.append(t)
    return triggers
