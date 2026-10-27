"""Mission designer: ONE creative model call writes a layered operation plan (JSON);
code checks it and deploys it in phases with the normal tools - fast (no model round
per unit) and richer than "a few guys in a town".

Plan:
{ "name": "...", "story": "...", "briefing": "radio text for the players",
  "secrets": ["true facts civilians may know"],
  "phases": [ {"name": "...", "trigger": "start | after_objective:OBJ1 | after_minutes:6 | players_near:<location>",
               "elements": [ ...see ELEMENTS... ]} ] }
"""
from __future__ import annotations

import math
import threading
import time

import random

COMPOSITIONS = ["fireteam", "squad", "sentries", "at_team", "engineers", "medics"]
ENCOUNTERS = ["civilian_checkpoint", "broken_vehicle", "refugees", "small_patrol"]
POSTURES = ["garrison", "defend", "patrol", "hold", "ambush"]
UNITS = {"fireteam": 4, "squad": 8, "sentries": 2, "at_team": 3, "engineers": 3, "medics": 2}
BUILDING_TYPES = ["military", "barracks", "tower", "house", "compound", "church", "mosque", "industrial", "office", "any"]
LIMITS = {"phases": 4, "elements": 18, "units": 48, "forces_per_phase": 5}

DESIGNER_SYS = """You design a short, layered Arma 3 operation for a live game master. Real military feel,
varied, fair for the number of players. Use ONLY the town names listed in NEARBY PLACES (or "<town>" with
offset_m / offset_bearing for spots around it). Never invent coordinates.

Build it in 2-4 PHASES so it unfolds over time instead of everything at once:
 phase 1 (trigger "start"): the main objective(s) with defenders that make sense (garrison in buildings,
   sentries on approaches, a patrol around the town), civilians with a briefed informant, a radio briefing.
 later phases: consequences - a counter-attack or QRF after an objective falls ("after_objective:OBJ1"),
   a secondary objective revealed by intel, an ambush on the likely route ("players_near:<town>"),
   or pressure late in the clock ("after_minutes:N").
Mix postures (garrison / defend / patrol / hold / ambush) and compositions. Keep it fair: total enemy
units within the budget given; never place enemies on top of the players.

ELEMENT TYPES (inside phases[].elements):
 {"type":"objective","id":"OBJ1","name":"Telos church","location":"Telos","radius":150,"kind":"clear|reach"}
 {"type":"force","side":"east","composition":"fireteam|squad|sentries|at_team","location":"Telos",
  "posture":"garrison|defend|patrol|hold|ambush","radius":80,"offset_m":0,"offset_bearing":0,
  "description":"who they are and why they're here, one line"}
 {"type":"civilians","location":"Telos","count":4,"informant_name":"Marek","informant_persona":"nervous baker","informant_knowledge":"true facts"}
 {"type":"radio","message":"briefing or update on the side net"}
 {"type":"hint","message":"short atmospheric line for the top-right box"}
 {"type":"encounter","kind":"civilian_checkpoint|broken_vehicle|refugees|small_patrol","location":"<town on the way>",
  "knowledge":"what the people there know or want (true facts / a rumour / a request for help)"}
A clear objective MUST have enemy forces placed at the same location in the same phase.
NO INVENTED DETAILS: the briefing, story and knowledge may only mention people, places and things that are
elements of this plan or towns in NEARBY PLACES (V007: "refugees by the well" - there was no well). A named
informant must be a civilians element with that informant_name.

ON THE WAY: a human Zeus makes the trip interesting. Add ONE phase with trigger "players_near:<a town on the
route between the players and the objective>" holding one encounter (people with something to say, or a
small patrol on hard). Keep it small - an encounter, not a battle."""


class PlanError(ValueError):
    pass


def validate_plan(plan: dict, resolve, budget_units=None, route_from=None, route_to=None) -> tuple[dict, list]:
    """Check and normalise a plan. Returns (plan, warnings). Raises PlanError if unusable.
    V007: if the plan has no encounter and the trip is long, an en-route encounter phase is added."""
    if not isinstance(plan, dict) or not isinstance(plan.get("phases"), list) or not plan["phases"]:
        raise PlanError("plan has no phases")
    warn, units, n_el = [], 0, 0
    budget = budget_units or LIMITS["units"]
    out_phases = []
    obj_ids = set()
    extras = {}
    for i, ph in enumerate(plan["phases"][:LIMITS["phases"]]):
        trig = str(ph.get("trigger") or ("start" if i == 0 else "after_minutes:5")).strip()
        if i == 0:
            trig = "start"
        kind = trig.split(":", 1)[0]
        if kind not in ("start", "after_objective", "after_minutes", "players_near"):
            warn.append(f"phase {i + 1}: unknown trigger {trig!r} -> after_minutes:5")
            trig, kind = "after_minutes:5", "after_minutes"
        trig_pos = None
        if kind == "players_near":
            trig_pos = resolve(trig.split(":", 1)[1])
            if trig_pos is None:
                warn.append(f"phase {i + 1}: trigger place unknown -> after_minutes:6")
                trig = "after_minutes:6"
        if kind == "after_minutes":
            try:
                float(trig.split(":", 1)[1])
            except (ValueError, IndexError):
                trig = "after_minutes:5"
        els, forces = [], 0
        for el in ph.get("elements") or []:
            if n_el >= LIMITS["elements"]:
                warn.append("element limit reached - rest dropped")
                break
            ty = el.get("type")
            e = dict(el)
            if ty in ("objective", "force", "civilians", "encounter", "stronghold", "hostage", "intel", "ambience"):
                p = resolve(e.get("location"), float(e.get("offset_m") or 0), float(e.get("offset_bearing") or 0)) \
                    if e.get("location") else None
                if p is None:
                    warn.append(f"{ty} at unknown location {e.get('location')!r} dropped")
                    continue
                e["pos"] = p
            if ty == "objective":
                e["id"] = str(e.get("id") or f"OBJ{len(obj_ids) + 1}").upper()
                e["kind"] = e.get("kind") if e.get("kind") in ("clear", "reach") else "clear"
                e["name"] = e.get("name") or e["id"]
                obj_ids.add(e["id"])
            elif ty == "force":
                if e.get("composition") not in COMPOSITIONS:
                    warn.append(f"force composition {e.get('composition')!r} -> fireteam")
                    e["composition"] = "fireteam"
                if e.get("posture") not in POSTURES:
                    e["posture"] = "defend"
                if e.get("side") not in ("east", "west", "independent"):
                    e["side"] = "east"
                if forces >= LIMITS["forces_per_phase"] or units + UNITS[e["composition"]] > budget:
                    warn.append(f"force {e['composition']} at {e['location']} dropped (unit budget {budget})")
                    continue
                forces += 1
                units += UNITS[e["composition"]]
            elif ty == "civilians":
                e["count"] = max(1, min(8, int(e.get("count") or 4)))
            elif ty == "encounter":
                if e.get("kind") not in ENCOUNTERS:
                    e["kind"] = random.choice(ENCOUNTERS[:3])
            elif ty == "stronghold":                                       # V009: garrison inside a real building
                e["side"] = e.get("side") if e.get("side") in ("east", "west", "independent") else "east"
                e["count"] = max(2, min(8, int(e.get("count") or 4)))
                if e.get("building") not in BUILDING_TYPES:
                    e["building"] = "any"
                if forces >= LIMITS["forces_per_phase"] or units + e["count"] > budget:
                    warn.append(f"stronghold at {e['location']} dropped (unit budget {budget})")
                    continue
                forces += 1
                units += e["count"]
            elif ty == "hostage":
                if extras.get("hostage", 0) >= 1:
                    warn.append("second hostage dropped")
                    continue
                e["guards"] = max(0, min(4, int(e.get("guards") if e.get("guards") is not None else 2)))
                if units + e["guards"] > budget:
                    e["guards"] = 0
                units += e["guards"]
                extras["hostage"] = 1
            elif ty == "intel":
                if extras.get("intel", 0) >= 2 or not str(e.get("text") or "").strip():
                    warn.append("intel dropped (max 2, needs text)")
                    continue
                if e.get("reveals"):
                    e["reveal_pos"] = resolve(e["reveals"])
                extras["intel"] = extras.get("intel", 0) + 1
            elif ty == "ambience":
                if any(x["type"] == "ambience" for x in els):
                    continue
                e["level"] = max(1, min(2, int(e.get("level") or 1)))
                e["intent"] = str(e.get("intent") or "lived-in")[:80]
            elif ty in ("radio", "hint"):
                if not str(e.get("message") or "").strip():
                    continue
            else:
                warn.append(f"unknown element type {ty!r} dropped")
                continue
            els.append(e)
            n_el += 1
        enc = any(e["type"] == "encounter" for e in els)
        out_phases.append({"name": ph.get("name") or f"Phase {i + 1}", "trigger": trig, "trigger_pos": trig_pos,
                           "trigger_radius": 900 if enc else 300, "elements": els, "deployed": False})
    if route_from and route_to and not any(e["type"] == "encounter" for ph in out_phases for e in ph["elements"]):
        d = math.dist(route_from[:2], route_to[:2])
        if d > 1500:
            mid = [round(route_from[0] + (route_to[0] - route_from[0]) * 0.45), round(route_from[1] + (route_to[1] - route_from[1]) * 0.45)]
            out_phases.append({"name": "On the way", "trigger": f"players_near:{mid}", "trigger_pos": mid, "trigger_radius": 900,
                               "elements": [{"type": "encounter", "kind": random.choice(ENCOUNTERS[:3]), "pos": mid,
                                             "location": mid, "knowledge": ""}], "deployed": False})
            warn.append("added an en-route encounter phase")
    # clear objectives need enemies in the same phase
    for ph in out_phases:
        for e in ph["elements"]:
            if e.get("type") == "objective" and e["kind"] == "clear":
                has = any(f.get("type") in ("force", "stronghold") and f.get("side") != "west" and math.dist(f["pos"], e["pos"]) < float(e.get("radius") or 150) + 100
                          for f in ph["elements"])
                if not has:
                    warn.append(f"{e['id']} had no defenders -> kind reach")
                    e["kind"] = "reach"
    if not any(ph["elements"] for ph in out_phases):
        raise PlanError("no usable elements")
    return {**{k: plan.get(k) for k in ("name", "story", "briefing", "secrets")}, "phases": out_phases,
            "units": units}, warn


class PhaseRunner:
    """Deploys plan phases through the normal tools when their trigger fires."""

    def __init__(self, tools, world, memory, log, on_phase=None):
        self.tools, self.world, self.memory, self.log = tools, world, memory, log
        self.on_phase = on_phase
        self.plan = None
        self.started = 0.0
        self._lock = threading.Lock()

    def load(self, plan):
        with self._lock:
            self.plan, self.started = plan, time.time()

    def active(self):
        return self.plan is not None

    def clear(self):
        with self._lock:
            self.plan = None

    def summary(self) -> str:
        if not self.plan:
            return ""
        parts = []
        for ph in self.plan["phases"]:
            parts.append(f"{ph['name']} [{ph['trigger']}] {'DEPLOYED' if ph['deployed'] else 'waiting'}")
        return f"MISSION PLAN '{self.plan.get('name')}': " + " | ".join(parts)

    def due(self, now=None) -> list:
        now = now or time.time()
        if not self.plan:
            return []
        objs = {str(o.get("id", "")).upper(): o for o in self.world.objectives()}
        out = []
        for ph in self.plan["phases"]:
            if ph["deployed"]:
                continue
            kind, _, arg = ph["trigger"].partition(":")
            fire = False
            if kind == "start":
                fire = True
            elif kind == "after_minutes":
                fire = now - self.started >= float(arg or 5) * 60
            elif kind == "after_objective":
                o = objs.get(arg.strip().upper())
                fire = bool(o) and o.get("state") == "captured"
            elif kind == "players_near" and ph.get("trigger_pos"):
                fire = any(math.dist(p["pos"][:2], ph["trigger_pos"]) < float(ph.get("trigger_radius", 300))
                           for p in self.world.players() if p.get("pos"))
            if fire:
                out.append(ph)
        return out

    def tick(self, now=None):
        for ph in self.due(now):
            ph["deployed"] = True
            self.deploy(ph)

    def auto_decorate(self, ph):
        """V010 decoration v2: every objective / stronghold gets a fitting, lived-in setting without being asked
        (unless the phase already dresses that spot). Runs in the background; the ambience limits still apply."""
        if not getattr(self, "decorate", True):
            return
        dressed = [e.get("pos") for e in ph["elements"] if e["type"] == "ambience"]
        spots = []
        for e in ph["elements"]:
            if e["type"] in ("objective", "stronghold") and e.get("pos") not in dressed and e.get("pos") not in [s[0] for s in spots]:
                who = e.get("side") or "enemy"
                spots.append((e["pos"], f"{who} position at {e.get('name') or e['pos']} ({ph['name']}): occupied, lived-in, not cluttered"))
        if not spots:
            return

        def run():
            for pos, intent in spots[:2]:
                r = self.tools.run("ambience", {"area": pos, "intent": intent, "level": 2}, "designer")
                self.log("game", f"  auto-decorate {pos}: {str(r)[:120]}")
        threading.Thread(target=run, daemon=True, name="auto-decorate").start()

    def deploy(self, ph) -> list:
        results = []
        secrets = "; ".join(self.plan.get("secrets") or []) if self.plan else ""
        for e in ph["elements"]:
            ty = e["type"]
            if ty == "objective":
                r = self.tools.run("set_objective", {"id": e["id"], "name": e["name"], "location": e["pos"],
                                                     "radius": float(e.get("radius") or 150), "kind": e["kind"]}, "designer")
            elif ty == "force":
                r = self.tools.run("place_units", {"side": e["side"], "composition": e["composition"], "location": e["pos"],
                                                   "posture": e["posture"], "radius": float(e.get("radius") or 80),
                                                   "description": e.get("description") or f"{e['composition']} - {ph['name']}",
                                                   "reason": f"plan {ph['name']}"}, "designer")
            elif ty == "civilians":
                before = set(self.world.npcs)
                r = self.tools.run("place_units", {"composition": "civilians", "location": e["pos"], "count": e["count"],
                                                   "posture": "wander", "reason": f"plan {ph['name']} town life"}, "designer")
                new = [k for k in self.world.npcs if k not in before]
                if new and (e.get("informant_knowledge") or secrets):
                    know = (e.get("informant_knowledge") or "") + (f" Also true: {secrets}" if secrets else "")
                    self.tools.run("brief_npc", {"npc": new[0], "persona": e.get("informant_persona") or "local who saw things",
                                                 "knowledge": know.strip(), "role": "informant",
                                                 **({"name": e["informant_name"]} if e.get("informant_name") else {})}, "designer")
            elif ty == "encounter":
                know = e.get("knowledge") or ""
                r = self.tools.run("encounter", {"kind": e["kind"], "location": e["pos"], "knowledge": know or secrets}, "designer")
            elif ty == "stronghold":
                r = self.tools.run("garrison_building", {"building": e["pos"], "building_type": e["building"], "side": e["side"],
                                                         "what": e.get("what") or "squad", "count": e["count"],
                                                         "description": e.get("description") or f"{e['side']} stronghold - {ph['name']}",
                                                         "reason": f"plan {ph['name']}"}, "designer")
            elif ty == "hostage":
                r = self.tools.run("hostage_situation", {"building": e["pos"], "building_type": e.get("building") or "house",
                                                         "hostage": e.get("hostage") or "civilian", "name": e.get("name") or "",
                                                         "persona": e.get("persona") or "", "knowledge": e.get("knowledge") or secrets,
                                                         "guards": e["guards"]}, "designer")
            elif ty == "intel":
                r = self.tools.run("place_intel", {"location": e["pos"], "item": e.get("item") or "documents", "text": e["text"],
                                                   "title": e.get("title") or "", **({"reveals": e["reveal_pos"]} if e.get("reveal_pos") else {})},
                                   "designer")
            elif ty == "ambience":
                r = self.tools.run("ambience", {"area": e["pos"], "intent": e["intent"], "level": e["level"]}, "designer")
            elif ty == "radio":
                r = self.tools.run("radio", {"message": e["message"]}, "designer")
            else:
                r = self.tools.run("gm_say", {"message": e["message"], "display": "hint"}, "designer")
            results.append(f"{ty}: {str(r)[:120]}")
            self.log("game", f"  plan {ph['name']} {ty}: {str(r)[:140]}")
        self.auto_decorate(ph)
        if self.on_phase:
            self.on_phase(ph, results)
        return results
