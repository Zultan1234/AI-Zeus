"""V014 CREATIVITY: operations built from independent dimensions, a reason that ties them together, consequences,
and a memory of what was played recently (so the same raid on Telos doesn't come back every evening).

Code draws two options for each dimension (objective type, faction motive, civilian situation, what is uncertain,
a complication, a consequence) and lists recent operations to avoid. The designer writes three one-line concepts,
picks one, explains the causal chain ("why"), and only then expands it - one call. Measured sites near the area
(site database) are offered so places are chosen, not invented."""
from __future__ import annotations

import json
import random
import time
from pathlib import Path

DIMENSIONS = {
    "motive": ["they are moving weapons to a buyer before dawn", "a local commander wants to prove himself", "they are paid by a smuggling ring",
               "revenge for a raid last month", "they hold the village to control the road", "they want a hostage to trade",
               "a split in their ranks - one cell wants out", "they are covering up a massacre"],
    "civilians": ["the village is scared and silent", "locals help the enemy out of fear", "a family begs for help with a missing son",
                  "the market still runs - people trade with both sides", "the town was emptied last week", "an aid worker is still there"],
    "uncertainty": ["the informant may be lying", "nobody knows how many are inside", "the target may already have moved",
                    "the intel is two days old", "the hostage might be in one of two houses", "friendly forces nearby have gone silent"],
    "complication": ["a convoy arrives during the op", "the weather turns", "a civilian runs to warn the enemy", "a second group nobody reported",
                     "the radio relay is down - no HQ for a while", "the extraction point is compromised", "a wounded local needs help"],
    "consequence": ["if they're late, the hostage is moved to a new place", "if civilians die, the town turns against them",
                    "success reveals the next target", "failure brings a counter-attack on the outpost", "a captured enemy talks - new lead",
                    "the smuggler flees north - a chase next time"],
}

DESIGNER_V14 = """

V014 - CONCEPT FIRST, REAL PLACES, REAL SCENES:
1. Write "concepts": three ONE-LINE concepts using the dimension options given (pick one per dimension, change them
   freely) - each different from RECENT OPERATIONS. Pick one ("concept") and write "why": the causal chain that ties
   objective, place, enemy motive and civilians together (2 sentences).
2. "consequences": {"success": "...", "failure": "...", "delay": "..."} - what changes in the world afterwards.
3. Places: use the SITES given (site:X..) for scenes and staging - they are measured; never invent coordinates.
4. Scenes: an element {"type":"composition","want":"checkpoint|camp|mortar|outpost|hq|supply cache|medical|...",
   "at":"site:X12","side":"east","people":3} builds a hand-made scene (fitted, verified, guards in towers / at guns).
   Prefer it over plain units for anything that should LOOK like a place.
5. "factions": {"enemy": "<words or faction class, e.g. 'rhs russian' / 'default'>", "friendly": "..."} only if the
   players asked for a mod faction (RHS...) - otherwise leave it out.
Prepare possibilities, activate them by events: if the players take another route, the operation still makes sense."""


class OpsHistory:
    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.items = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            self.items = []

    def add(self, plan: dict, area: str):
        self.items.append({"t": time.time(), "date": time.strftime("%Y-%m-%d"), "name": plan.get("name"), "type": plan.get("type"),
                           "area": area, "concept": str(plan.get("concept") or "")[:140], "twists": [], "outcome": ""})
        self.items = self.items[-12:]
        self.save()

    def outcome(self, text: str):
        if self.items:
            self.items[-1]["outcome"] = str(text)[:120]
            self.save()

    def save(self):
        try:
            self.path.write_text(json.dumps(self.items, indent=1), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def recent_line(self, n=5) -> str:
        return " | ".join(f"{i.get('type') or '?'} at {i.get('area') or '?'} ({i.get('concept') or i.get('name') or ''})"[:120] for i in self.items[-n:])


def dimensions(rnd=random) -> dict:
    return {k: rnd.sample(v, 2) for k, v in DIMENSIONS.items()}


def designer_payload_extra(history: OpsHistory, sites_lines: list, rnd=random) -> dict:
    return {"dimension_options": dimensions(rnd), "recent_operations_avoid": history.recent_line() or "none yet",
            "sites_near_area": sites_lines[:10]}
