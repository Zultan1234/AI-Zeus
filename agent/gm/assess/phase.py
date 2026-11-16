"""Phase rules (moved from V020P curator/assess.py, unchanged).

  contact   fire exchanged, casualties or hostile awareness in the last `contact_decay_s`
  recovery  after contact, until `recovery_floor_s` has passed AND the players move again
  staging   every living player inside the base radius, no hostile awareness
  movement  otherwise
  unknown   no fresh situation report (and no contact)
When two phases are close the belief is split, and the Desk applies the stricter vetoes of the two.
The phases `briefing` and `ending` and the player-hit rule of D2 §3.2 are added in WP7.
"""
from __future__ import annotations

from gm.world.places import dist

PHASES = ("staging", "movement", "contact", "recovery", "unknown")
COMBAT_EVENTS = ("killed", "player_hit", "shots")


def fight_death(d: dict, names: set, w) -> bool:
    """A death is contact evidence only when it comes from a fight: a player killed by someone else, or a player
    killing an enemy soldier. A player dying in his own crash is a casualty, not contact (found in game)."""
    victim_is_player = str(d.get("name")) in names or d.get("player") is True
    if victim_is_player:
        by = str(d.get("by") or "")
        return d.get("byPlayer") is False and bool(by or d.get("weapon")) and by != str(d.get("name"))
    if d.get("byPlayer") and d.get("kind") == "man":
        psides = {p.get("side") for p in w.players if p.get("side")}
        return str(d.get("side") or "") not in psides
    return False


def contact_evidence(w, now: float, a: dict, players: list, names: set, enemies: list) -> tuple[list, list]:
    """-> (evidence [(t, text)], aware enemy groups)."""
    evidence = []
    for t, ty, d in w.events_since(now - a["contact_decay_s"], COMBAT_EVENTS):
        if ty == "player_hit":
            evidence.append((t, f"{d.get('player')} hit from {d.get('from')}"))
        elif ty == "killed" and fight_death(d, names, w):
            evidence.append((t, d.get("text") or f"{d.get('name')} killed"))
        elif ty == "shots":
            shooter = next((p for p in players if p.get("name") == d.get("player")), None)
            if shooter and any(dist(shooter["pos"], g.get("pos")) <= a["hostile_near_m"] for g in enemies):
                evidence.append((t, f"{d.get('player')} fired with hostiles near"))
    aware = [g for g in enemies if (g.get("knows") or 0) >= a["awareness_knows"]
             and any(dist(p["pos"], g.get("pos")) <= a["awareness_dist_m"] for p in players)]
    if aware and w.sit_t >= now - a["contact_decay_s"]:
        evidence.append((w.sit_t, "aware: " + ", ".join(f"{g.get('name') or g.get('id')} knows {g.get('knows')}"
                                                       for g in aware)))
    return evidence, aware


def top_phase(fresh: bool, in_contact: bool, recovering: bool, at_base: bool, aware: list) -> str:
    if not fresh and not in_contact:
        return "unknown"                       # no situation report: say so instead of guessing
    if in_contact:
        return "contact"
    if recovering:
        return "recovery"
    if at_base and not aware:
        return "staging"
    return "movement"


def belief(top: str, last_contact_ev, now: float, a: dict, near_edge: bool) -> dict:
    b = {k: 0.0 for k in PHASES}
    b[top] = 1.0
    age = now - last_contact_ev if last_contact_ev is not None else None
    if top == "contact" and age is not None and age >= 0.66 * a["contact_decay_s"]:
        b.update(contact=0.5, recovery=0.5)
    elif top in ("staging", "movement") and near_edge:
        b.update(staging=0.5, movement=0.5)
    return b
