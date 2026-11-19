"""V022: /plan - make the plan file from operation.json's briefing, once, before play.

Three model calls: the V018 premise (story, area, objectives, people), the V020 designer (real measured sites,
compositions, forces), then the events and twists (EVENTS_SYS below) with HQ's starting knowledge. The plan is checked
(opfile.check_plan) and the events call is repeated once with the problems if it is dull or unsafe.
"""
from __future__ import annotations

import json
import time

from zeus22.opfile import EVENT_KINDS, TRIGGERS, check_plan

EVENTS_SYS = """You plan the EVENTS AND TWISTS of one Arma 3 co-op operation run by an AI Zeus (game master). The
operation (story, area, objectives, forces) is already designed; you add what HAPPENS during play so it feels like a
good human Zeus ran it. Output JSON only.

{"hq_knows": ["what HQ (the players' command, on the radio) is allowed to know at the start - briefing facts, the
   objective place, known risks such as 'unconfirmed reports of mines off the roads'; NEVER exact enemy positions or
   numbers unless a source would really have them"],
 "events": [{"id": "E1", "kind": "pressure|information|choice|atmosphere|relief|twist|endgame",
   "when": {"after_min": 10} | {"objective_done": "O1"} | {"players_near": "<town or place name>", "radius_m": 500} |
           {"quiet_min": 6} | {"after_contact": true} | {"players_at_base": true} | {"manual": true},
   "what": "ONE order in plain words for Zeus to carry out with his tools (who/what, where relative to the players or a
            named place, what it should do). Concrete and buildable.",
   "telegraph": "how the players can learn of it BEFORE it can hurt them (a radio intercept, a visible sign, a local's
                 warning) - required for mines, IEDs, mortars, snipers, anything that kills unseen",
   "hq_learns": "what HQ may say about it and from which source (e.g. 'patrol reports a truck heading to the port'),
                 or empty if HQ would not know",
   "fire_in_contact": false}],
 "notes": "one or two lines for the owner: the shape of the operation and what to watch"}

WHAT GOOD OPERATIONS LOOK LIKE (from recorded human-Zeus operations and our own playtests):
- Pressure comes mostly from things placed just ahead of the players, out of their sight: a suspicious civilian car
  on the road, a stopped enemy vehicle, a sandbagged post on a hill, a checkpoint, a large IED that can be found and
  destroyed, a vehicle racing past, civilians wandering near a firefight, a convoy passing at the right moment.
- Liked: HQ warning once that a squad or a helicopter is moving on the players during a fight; HQ authorising
  ("weapons free in town") and steering ("proceed to the evacuation point"); a late task that reshapes the ending
  (a captive to rescue, an evacuation to hold until pickup); transport replaced after a disaster; a quick "Negative".
- Disliked: mines or snipers nobody warned about; warnings that came too late; enemies reappearing on ground the
  players already cleared; promises with nothing behind them (captives that were never created); a roadblock in the
  middle of a town; enemies standing in the open; HQ inventing damage reports; travelling to a goal that was closed.
- Leave the players alone while they organise themselves. One thing at a time. The endgame is where HQ talks most.

V024 - SHAPE OF A GOOD OPERATION (the owner, after the V023 playtest):
- TRAVEL: the operation is spread out. The first objective is 2-5 km from HQ; stages are 0.8-2 km apart. The journey is
  part of the fun: 2-3 DIVERSIONS happen ON THE WAY between stages - a civilian flagging the players down for help, a
  broken-down car, a checkpoint, refugees, an ambush on the road, a suicide bomber (only if the story has insurgents
  and it was telegraphed by the setting), a crashed vehicle with something useful. Most diversions are NOT on the map
  ("marker": "none") - they just happen; some get only a "?" ("marker": "question"). They prolong and colour the trip.
- ONE TASK AT A TIME: the players only ever see the current objective. The next one appears when the current is done.
  If a player asks for an alternative, Zeus may then offer one.
- FEW PROPS: a scene is a few objects that matter, not dozens; at most one camo net per scene and only where it makes
  sense; nothing on a road unless it is a roadblock or checkpoint.

RULES:
1. 6 to 9 events, at least 2 of them diversions on the travel legs. Required kinds: at least one "twist" that changes the plan (the target moved, the informant lies,
   reinforcements cut the exit, a second objective appears, weather turns), one "atmosphere" (civilians, town life,
   a local who talks), one "relief" (a friendly patrol, a supply drop, a vehicle found, a wounded civilian who gives
   a clue) and one "endgame" (extraction under pressure, a counterattack at the edge of the objective, a last push).
2. Spread them over the operation: something within the first 10 minutes of travel, pressure before and after the
   main objective, a twist roughly in the middle, the endgame after the main objective.
3. Never create anything inside an area the players just cleared; reinforcements arrive by moving in from outside.
4. Every event must be buildable with Zeus's tools: encounter (civilian car, checkpoint, refugees, small patrol on the
   road ahead), road_ambush, ied, minefield (only telegraphed), qrf, convoy, vehicle_patrol, mortar_team, sniper_team
   (within 350 m, telegraphed), downed_aircraft, hostage_situation, hvt, place_intel, civilian_life / town_life,
   civ_react, npc_say, nearby_help, send_support, transport, spawn_vehicle, place_composition / build_scene,
   set_environment (weather, time), garrison_building, defend_position, surrender, radio (HQ).
5. Use the players' real names only if given. Fit the difficulty and the twists level: low = 5 events, gentle;
   normal = 6; high = 7-8 with sharper twists.
6. Use only place names from AREA_PLACES or the operation's area, or positions relative to the players.
7. OWNER_IDEAS_ZEUS_ONLY are the owner's own story beats: build the events from them first (keep their order and
   spirit), then fill the gaps. They are secret: never put them in hq_knows unless a beat says HQ learns it.
"""


class Planner:
    def __init__(self, ctx, cfg, opfile, log=None):
        self.ctx, self.cfg, self.op = ctx, cfg, opfile
        self.log = log or (lambda k, t: None)

    def _client(self):
        return self.ctx["client"]

    def _events_call(self, payload: dict) -> dict:
        p, _usage = self._client().json_call("role:designer", EVENTS_SYS, payload, 3000, temperature=0.9)
        return p if isinstance(p, dict) else {}

    def make(self, keep_premise: bool = False) -> tuple[bool, str]:
        """Blocking (1-3 minutes). -> (ok, words for the console)."""
        from zeus18 import premise as P  # noqa: PLC0415
        from zeus22.opfile import Plan  # noqa: PLC0415
        ctl = self.ctx.get("controller")
        if ctl is None:
            return False, "the operation controller is off (features.mission_designer / operations)"
        if not self.ctx["state"].ready():
            return False, "the game is not connected yet (no world state): start the mission first"
        briefing = self.op.briefing
        if not briefing:
            return False, "operation.json has no briefing"
        path = self.op.plan_path()
        old = Plan(path) if path.exists() else None
        # 1. premise
        if keep_premise and old is not None and old.data.get("premise"):
            prem = dict(old.data["premise"])
        else:
            disc = ctl._discovery_payload({"request": briefing})
            req = (f"{briefing}\nPlayers: {self.op.data.get('players') or 'see PLAYERS'}. Difficulty: "
                   f"{self.op.data.get('difficulty')}."
                   + (f"\nThe owner's story notes (secret from the players): {self.op.zeus_only}" if self.op.zeus_only else ""))
            prem = ctl._premise_call(P.PREMISE_SYS, {"REQUEST": req, **disc})
            if not prem:
                return False, "the premise call failed (model)"
            prem, probs = P.clean_premise(prem, [t["name"] for t in disc["TOWNS"]])
            if not prem.get("area"):
                return False, "no usable area near HQ for this briefing: " + "; ".join(probs)
        self.log("op", f"/plan: premise '{prem.get('title')}' in {prem.get('area')}")
        # 2. design (real sites, compositions, forces)
        design, warns = None, []
        try:
            design, warns = self.ctx["tools"].plan_operation(ctl._designer_args(prem))
        except Exception as e:                              # noqa: BLE001
            warns = [f"designer failed: {e}"]
        self.log("op", f"/plan: design {'ok' if design else 'none'} {('; '.join(map(str, warns)))[:160]}")
        # 3. events
        st = self.ctx["state"]
        try:
            area_pos = st.resolve(prem["area"], 0, 0)
            places = [p.get("name") for p in st.places_near(area_pos, 12)] if area_pos else []
        except Exception:                                   # noqa: BLE001
            places = []
        payload = {"BRIEFING": briefing, "ZEUS_BEHAVIOR": self.op.behavior, "PREMISE": prem,
                   "OWNER_IDEAS_ZEUS_ONLY": self.op.zeus_only or "(none - invent)",
                   "DESIGN_SUMMARY": _design_summary(design), "AREA_PLACES": places,
                   "PLAYERS": [p.get("name") for p in st.players()], "DIFFICULTY": self.op.data.get("difficulty"),
                   "TWISTS_LEVEL": self.op.data.get("twists"), "HQ_INTEL_SOURCES": self.op.data.get("hq_intel_sources")}
        ev = self._events_call(payload)
        data = {"version": 1, "made": time.strftime("%Y-%m-%d %H:%M"), "from_briefing": briefing, "premise": prem,
                "design": design, "design_warnings": [str(w)[:200] for w in warns or []],
                "hq_knows": ev.get("hq_knows") or [], "events": _clean_events(ev.get("events")),
                "notes": ev.get("notes") or ""}
        probs = check_plan(data)
        if probs:
            self.log("op", f"/plan: events need work ({'; '.join(probs)[:200]}) - asking once more")
            ev2 = self._events_call(dict(payload, PROBLEMS_WITH_YOUR_LAST_ANSWER=probs, LAST_ANSWER=ev))
            if ev2.get("events"):
                data.update(hq_knows=ev2.get("hq_knows") or data["hq_knows"], events=_clean_events(ev2["events"]),
                            notes=ev2.get("notes") or data["notes"])
            probs = check_plan(data)
        plan = Plan(path)
        plan.data = data
        plan.save()
        if not self.op.data.get("plan_file"):
            try:
                rel = path.relative_to(self.op.path.parent)
            except ValueError:
                rel = path
            self.op.data["plan_file"] = str(rel).replace("\\", "/")
            self.op.save()
        msg = (f"plan saved: {path.name} ({prem.get('title')}, {prem.get('area')}, {len(data['events'])} events)"
               + (f" - still: {'; '.join(probs)}" if probs else "") + f". Read {path.with_suffix('.md').name}; "
               "edit either file if you like, then /op start.")
        return True, msg


def _clean_events(evs) -> list:
    out = []
    for i, e in enumerate(evs or []):
        if not isinstance(e, dict):
            continue
        e = dict(e)
        e["id"] = str(e.get("id") or f"E{i + 1}")
        if e.get("kind") not in EVENT_KINDS:
            e["kind"] = "pressure"
        w = e.get("when")
        if not isinstance(w, dict) or not any(k in TRIGGERS for k in w):
            e["when"] = {"after_min": 5 + 7 * i}
        e["done"] = False
        out.append(e)
    return out[:10]


def _design_summary(design) -> dict:
    if not isinstance(design, dict):
        return {}
    keep = {}
    for k in ("name", "concept", "why", "story", "area", "phases", "elements", "consequences"):
        if k in design:
            keep[k] = design[k]
    s = json.dumps(keep, ensure_ascii=False)
    return json.loads(s) if len(s) < 6000 else {"name": design.get("name"), "concept": design.get("concept"),
                                                   "story": design.get("story")}
