"""V012 STRUCTURED OPERATIONS.

V011: ops felt random, some tasks had nothing at them, and the designer's answer was cut off (16k tokens).
* Every operation has a TYPE with a fixed arc (brief -> infil -> objective -> complication -> exfil -> debrief), so
  it reads like a real mission. The designer only fills the arc (short JSON, thinking off -> no more cut-offs).
* New plan elements: "set" (a composition WITH PEOPLE: checkpoint, roadblock, aa_site, mortar_pit, camp, command_post,
  mg_nest, observation_post, supply_cache, field_helipad...) and "twist" (a card from the twist deck at that moment).
* CONTENT CHECK: when a phase deploys, every objective must have something physical at it (enemies, a set, a
  hostage, intel). If not, code adds a fitting set piece + sentries there - no more empty tasks.
"""
from __future__ import annotations

import math
import re

from zeus6.designer import PhaseRunner, PlanError, validate_plan  # noqa: F401

from . import sets as S

OP_TYPES = {
    "raid": "hit an enemy position: infil -> objective with defenders + a set piece (command_post / supply_cache) -> "
            "counter-attack or QRF after it falls -> exfil",
    "rescue": "free a hostage: intel or informant on the way -> the house with the hostage (hostage element + guards) -> "
              "the enemy notices (QRF / pursuit) -> extract the hostage",
    "hvt": "capture or kill an officer: find him (informant / intel) -> his position (command_post set + guards) -> "
           "he tries to flee or reinforcements -> exfil",
    "convoy_ambush": "stop an enemy convoy: get to the road in time -> pick the ambush spot -> the convoy (convoy skill) -> "
                     "the escort reacts -> exfil",
    "defend": "hold a place: set up (time) -> waves (defend_position) -> a last push -> relief",
    "recon": "find and report: approach without being seen -> observation (sentries, a checkpoint, a camp) -> intel -> "
             "get out unseen (a patrol on the way back)",
    "sabotage": "destroy something: approach -> the target (aa_site / supply_cache / mortar_pit / comms) with guards -> "
                "alarm (QRF) -> exfil",
    "csar": "a crashed aircraft: reach the crash site (downed_aircraft) before the enemy -> defend the survivors -> extract",
}

DESIGNER_V12 = """

V012 - THE OPERATION HAS A TYPE AND AN ARC (it must read like a real mission, never a random pile of tasks):
Put "type" in the plan: one of """ + ", ".join(OP_TYPES) + """.
""" + "\n".join(f" - {k}: {v}" for k, v in OP_TYPES.items()) + """
Phase 1 = briefing + infil/first objective; then the main objective; then ONE complication; the last phase = exfil
(a "radio" element saying where to go / the extraction). Every objective gets something physical AT it: defenders,
a set, a hostage or intel - never an empty task.
NEW ELEMENTS:
 {"type":"set","set":"<name>","location":"<town or town with offset>","side":"east"}  a composition WITH PEOPLE
   (guards posed, MGs manned) placed where it belongs: checkpoint/roadblock ACROSS a road, aa_site / observation_post
   on high ground, mortar_pit behind cover, camp hidden in trees, command_post next to a building. SETS: """ + ", ".join(S.sets()) + """
 {"type":"twist","card":"aa_on_route|qrf|mortar|ied|sniper|radio_intercept|downed_pilot|convoy"}  the complication
KEEP THE JSON SHORT: at most 4 phases, at most 12 elements, one-line descriptions. No commentary outside the JSON."""

SET_FOR = [(re.compile(r"\bcheck ?point|road ?block|vehicle control|\bvcp\b", re.I), "checkpoint"),
           (re.compile(r"\b(aa|anti-?air|igla|sam|air defen[cs]e)\b", re.I), "aa_site"),
           (re.compile(r"\bmortar", re.I), "mortar_pit"),
           (re.compile(r"\b(cache|supply|supplies|depot|dump|stash|weapons)\b", re.I), "supply_cache"),
           (re.compile(r"\b(command|hq|headquarters|officer|commander|leader|hvt)\b", re.I), "command_post"),
           (re.compile(r"\b(camp|hideout|bivouac)\b", re.I), "camp"),
           (re.compile(r"\b(observation|outpost|op\b|relay|radio|comms|antenna|tower|lookout)\b", re.I), "observation_post"),
           (re.compile(r"\b(mg|machine ?gun|nest|bunker|position)\b", re.I), "mg_nest")]


def set_for(text: str) -> str | None:
    for rx, name in SET_FOR:
        if rx.search(str(text or "")):
            return name
    return None


def validate_plan12(plan: dict, resolve, budget_units=None, route_from=None, route_to=None) -> tuple[dict, list]:
    """V011 validation + V012 elements (set / twist) kept per phase, + the op type."""
    if not isinstance(plan, dict) or not isinstance(plan.get("phases"), list):
        raise PlanError("plan has no phases")
    extra, slim = [], []
    for ph in plan["phases"][:4]:
        els = ph.get("elements") or []
        keep, mine = [], []
        for e in els:
            (mine if isinstance(e, dict) and e.get("type") in ("set", "twist") else keep).append(e)
        if not keep:
            keep = [{"type": "hint", "message": str(ph.get("name") or "...")}]
        extra.append(mine)
        slim.append({**ph, "elements": keep})
    out, warns = validate_plan({**plan, "phases": slim}, resolve, budget_units, route_from, route_to)
    for i, ph in enumerate(out["phases"]):
        if i >= len(extra):
            break
        for e in extra[i]:
            if e["type"] == "set":
                name = str(e.get("set") or "").lower()
                if name not in S.sets():
                    warns.append(f"unknown set {name!r} dropped")
                    continue
                p = resolve(e.get("location"), float(e.get("offset_m") or 0), float(e.get("offset_bearing") or 0)) if e.get("location") else None
                if p is None:
                    warns.append(f"set {name} at unknown location dropped")
                    continue
                ph["elements"].append({**e, "set": name, "pos": p, "side": e.get("side") if e.get("side") in ("east", "west", "independent", "civilian") else "east"})
            else:
                ph["elements"].append({"type": "twist", "card": str(e.get("card") or "qrf")})
        ph["elements"] = [x for x in ph["elements"] if not (x.get("type") == "hint" and x.get("message") == ph["name"] and len(ph["elements"]) > 1)]
    t = str(plan.get("type") or "").lower()
    out["type"] = t if t in OP_TYPES else "raid"
    if t not in OP_TYPES:
        warns.append(f"op type {t!r} -> raid")
    return out, warns


class PhaseRunner12(PhaseRunner):
    """Deploys V011 elements as before, plus sets and twists, then checks every objective has content."""

    def __init__(self, tools, world, memory, log, on_phase=None, deck=None):
        super().__init__(tools, world, memory, log, on_phase)
        self.deck = deck

    def deploy(self, ph) -> list:
        v11 = [e for e in ph["elements"] if e["type"] not in ("set", "twist")]
        mine = [e for e in ph["elements"] if e["type"] in ("set", "twist")]
        saved = ph["elements"]
        ph["elements"] = v11
        self._cur_sets = [e["pos"] for e in mine if e["type"] == "set"]
        on_phase, self.on_phase = self.on_phase, None
        try:
            results = super().deploy(ph)
        finally:
            ph["elements"] = saved
            self.on_phase = on_phase
        for e in mine:
            if e["type"] == "set":
                r = self.tools.run("build_set", {"set": e["set"], "at": list(e["pos"][:2]), "side": e.get("side") or "east",
                                                 "description": e.get("description") or f"{e['set']} - {ph['name']}"}, "designer")
            else:
                deck = self.deck
                r = "no twist deck"
                if deck is not None:
                    v = deck.view()
                    ok, text, line = deck.play(e["card"], v)
                    r = ("played: " if ok else "not possible: ") + text
                    if ok and line and getattr(self, "voice", None):
                        self.voice(line)
            results.append(f"{e['type']}: {str(r)[:120]}")
            self.log("game", f"  plan {ph['name']} {e['type']}: {str(r)[:140]}")
        results += self.content_check(ph)
        if self.on_phase:
            self.on_phase(ph, results)
        return results

    def auto_decorate(self, ph):
        """V012: an objective whose name says what it is (a checkpoint, an AA site, a cache, a command post...) gets
        that SET with its people ($0, code); the rest gets the decoration officer as before."""
        if not getattr(self, "decorate", True):
            return
        sets_here = list(getattr(self, "_cur_sets", [])) + [e["pos"] for e in ph["elements"] if e["type"] == "set"]
        rest = []
        for e in ph["elements"]:
            if e["type"] not in ("objective", "stronghold"):
                continue
            if any(math.dist(p[:2], e["pos"][:2]) < 150 for p in sets_here):
                continue
            name = set_for(f"{e.get('name', '')} {e.get('description', '')}")
            if name:
                r = self.tools.run("build_set", {"set": name, "at": list(e["pos"][:2]), "side": e.get("side") or "east",
                                                 "description": f"{name} at {e.get('name') or e.get('description') or ph['name']}"}, "designer")
                self.log("game", f"  plan {ph['name']} set for {e.get('name') or e['type']}: {str(r)[:120]}")
                sets_here.append(e["pos"])
            else:
                rest.append(e)
        if rest:
            saved = ph["elements"]
            ph["elements"] = rest
            try:
                super().auto_decorate(ph)
            finally:
                ph["elements"] = saved

    def content_check(self, ph) -> list:
        """Every objective of this phase must have something physical within its radius (+100 m)."""
        out = []
        for o in [e for e in ph["elements"] if e["type"] == "objective"]:
            r = float(o.get("radius") or 150) + 100
            has = any(e is not o and e.get("pos") and math.dist(e["pos"][:2], o["pos"][:2]) <= r and
                      e["type"] in ("force", "stronghold", "hostage", "intel", "set", "civilians") for e in ph["elements"])
            if has:
                continue
            name = set_for(f"{o.get('name')} {o.get('description', '')}") or "observation_post"
            r1 = self.tools.run("build_set", {"set": name, "at": list(o["pos"][:2]), "side": "east",
                                              "description": f"{name} at objective {o.get('name')} (content check)"}, "designer")
            r2 = self.tools.run("place_units", {"side": "east", "composition": "sentries", "location": list(o["pos"][:2]), "posture": "defend",
                                                "radius": 60, "description": f"guards at {o.get('name')}", "reason": "content check"}, "designer")
            line = f"content check: objective {o.get('name')} was EMPTY -> {name}: {str(r1)[:80]}; sentries: {str(r2)[:60]}"
            self.log("warn", "  " + line)
            out.append(line)
        return out
