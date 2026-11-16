"""Budgets (moved from V020P curator/desk.py). In WP0 one budget exists, as in V020P: at most one perceivable
GM-initiated change per window. The budgets of D2 §6.3 (lines, intel, pressure, units) are added in WP7."""
from __future__ import annotations


def window_used(desk, now: float) -> bool:
    """True while the last perceivable GM-initiated change is younger than the window."""
    return desk.last_perceivable is not None and now - desk.last_perceivable < desk.d["perceivable_window_s"]


def spend_change(desk, now: float):
    desk.last_perceivable = now
