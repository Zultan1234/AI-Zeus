"""Check-in schedule (moved from V020P curator/desk.py, unchanged).

Staging every 300 s, movement every 120 s, none in contact, one 60 s after contact ends. A HOLD may ask for a longer
gap, capped per phase (movement 360 s, staging 600 s). The minimum spacing of model calls is checked in desk.decide.
"""
from __future__ import annotations


def on_phase(desk, phase: str, now: float):
    """Called when the phase changed: arm the after-contact check-in, and move the next check-in."""
    if desk.last_phase == "contact":
        desk.recovery_checkin_due = now + desk.d["recovery_checkin_after_s"]
    if phase in desk.d["checkin_s"]:
        desk.next_checkin = min(desk.next_checkin, now + desk.d["checkin_s"][phase]) \
            if desk.last_phase in desk.d["checkin_s"] else now + desk.d["checkin_s"][phase]


def due(desk, phase: str, now: float):
    """-> "checkin_after_contact", "checkin" or None (no scheduled check-ins in contact)."""
    if phase == "contact":
        return None
    if desk.recovery_checkin_due is not None and now >= desk.recovery_checkin_due:
        desk.recovery_checkin_due = None
        return "checkin_after_contact"
    if phase in desk.d["checkin_s"] and now >= desk.next_checkin:
        return "checkin"
    return None


def after_trigger(desk, phase: str, trigger: str, now: float):
    """A provisional next check-in when a check-in-like trigger is decided; the model's answer may change it."""
    gap = desk.d["checkin_s"].get(phase)
    if gap and trigger in ("checkin", "checkin_after_contact", "drought", "standdown_end"):
        desk.next_checkin = now + gap
    return gap


def after_hold(desk, phase: str, hold: dict, now: float):
    """The model held and asked for its next look: honour it within the phase's cap (at least 30 s)."""
    gap = desk.d["checkin_s"].get(phase)
    if gap:
        try:
            want = float(hold.get("next_look_s") or gap)
        except (TypeError, ValueError):
            want = gap
        cap = desk.d["max_gap_after_hold_s"].get(phase, gap)
        desk.next_checkin = now + min(max(30.0, want), cap)
