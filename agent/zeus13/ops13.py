"""V013 operations: towns that fit the story, and complications ON THE WAY.

* "towns" in the plan: how each town in the operation lives (an enemy-held village is nearly empty and fearful, the
  contact's village is calm with a market, a town the enemy evacuated is empty). Code builds the people.
* a twist element may say "on": "travel" - the deck holds it until the players are driving / flying.
* the briefing may only name what the plan really creates (the promise check refuses captives / mortars / contacts
  that don't exist).
"""
from __future__ import annotations

from zeus12.ops import PhaseRunner12, validate_plan12

from .twists13 import AIR_CARDS, CAR_CARDS, FOOT_CARDS

TRAVEL_CARDS = sorted(set(CAR_CARDS + AIR_CARDS + FOOT_CARDS))

DESIGNER_V13 = """

V013 - TOWNS AND THE WAY THERE:
"towns": [{"town":"<map name>","level":"none|low|normal|busy","mood":"calm|tense|fearful","police":true,"market":true,
           "cars":"locked|mixed|open"}]  how each town of the operation LIVES (1-3 towns). Think like the story: a village
  the enemy holds = low + fearful, no police, no market; the contact's village = normal + calm; a town the enemy
  emptied = none; the town by the players' base = normal + calm.
A complication on the way: {"type":"twist","card":"<card>","on":"travel"} - it waits until the players are driving or
  flying. Cards for the way: """ + ", ".join(TRAVEL_CARDS) + """. One per operation is plenty.
The briefing names only what this plan creates (no captives, mortars or contacts that are not in an element)."""


LEVELS, MOODS, CARS = ("none", "low", "normal", "busy"), ("calm", "tense", "fearful"), ("locked", "mixed", "open")


def validate_plan13(plan: dict, resolve, budget_units=None, route_from=None, route_to=None) -> tuple[dict, list]:
    """V012 validation + the plan's towns + twists that wait for travel ("on": "travel")."""
    raw_on = []
    for ph in (plan.get("phases") or [])[:4] if isinstance(plan, dict) else []:
        raw_on.append([str(e.get("on") or "") for e in ph.get("elements") or [] if isinstance(e, dict) and e.get("type") == "twist"])
    out, warns = validate_plan12(plan, resolve, budget_units, route_from, route_to)
    for i, ph in enumerate(out["phases"]):
        ons = list(raw_on[i]) if i < len(raw_on) else []
        for e in ph["elements"]:
            if e.get("type") == "twist" and ons:
                on = ons.pop(0).lower()
                if on == "travel":
                    e["on"] = "travel"
    towns = []
    for t in (plan.get("towns") or [])[:3] if isinstance(plan.get("towns"), list) else []:
        if not isinstance(t, dict) or not t.get("town"):
            continue
        towns.append({"town": str(t["town"])[:40], "level": t.get("level") if t.get("level") in LEVELS else "normal",
                      "mood": t.get("mood") if t.get("mood") in MOODS else "calm",
                      "police": t.get("police") if isinstance(t.get("police"), bool) else None,
                      "market": t.get("market") if isinstance(t.get("market"), bool) else None,
                      "cars": t.get("cars") if t.get("cars") in CARS else None})
    out["towns"] = towns
    return out, warns


class PhaseRunner13(PhaseRunner12):
    def __init__(self, tools, world, memory, log, on_phase=None, deck=None, life=None):
        super().__init__(tools, world, memory, log, on_phase, deck)
        self.life = life

    def load(self, plan):
        r = super().load(plan)
        if self.life is not None and isinstance(plan, dict):
            op = getattr(self.memory, "operation", None) or {}
            try:
                for line in self.life.for_operation(plan, str(op.get("area") or ""), op.get("area_pos")):
                    self.log("game", f"  plan town: {line[:140]}")
            except Exception as e:  # noqa: BLE001
                self.log("warn", f"  plan towns: {e}")
        return r

    def deploy(self, ph) -> list:
        travel = [e for e in ph["elements"] if e.get("type") == "twist" and str(e.get("on", "")).lower() == "travel"]
        if travel and self.deck is not None and hasattr(self.deck, "queue"):
            ph["elements"] = [e for e in ph["elements"] if e not in travel]
            try:
                for e in travel:
                    self.deck.queue(str(e.get("card") or "ambush_ahead"))
                results = super().deploy(ph)
            finally:
                ph["elements"] = ph["elements"] + travel
            return results + [f"twist {e.get('card')}: waits for the players to travel" for e in travel]
        return super().deploy(ph)
