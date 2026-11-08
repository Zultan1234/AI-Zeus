"""V014 tools (a mixin placed BEFORE Tools13):

new  sites            measured places near somewhere, for a purpose (site:X.. ids work in every tool)
     compositions     hand-made scenes that fit a request (ZEC / ALiVE library + Eden / workshop imports)
     build_scene build a scene: pick it, fit it to a site, spawn, verify, repair, guards - or say why not
     look             a screenshot of the host's view checked by the vision model (no camera takeover)
     passive          make an enemy group passive / parley (hold fire, weapons lowered, talk) - or hostile again
     set_faction      a side uses a loaded faction (RHS, 3CB, ...)
     build_course     a race course (cones, tyre walls, slalom, start / finish) on flat open ground
     describe_building the measured truth about a building (size, storeys) - never colour / size from a class name
changed
     design_operation concept first (dimensions + recent ops), measured sites, scenes, factions, operation record,
                      a "planning it" line to the players right away (V013: 10 silent minutes)
     assign_task      an OPERATION goes to design_operation (V013: "large op" became a slow deploy task)
     spawn_vehicle    a vehicle is never a man class (V013: "Hunter" = rhsgref_nat_hunter, a soldier)
     find_building / garrison_building / hostage_situation / place_intel: measured building facts and storey
     puppet           a stuck person is unstuck and tried again (V013: the posed worker never moved)
     npc_say          concrete things an NPC claims exist are made real (claims.py); promises are recorded
     radio / gm_say   what the players are told goes into the operation record
every world-changing call gets an action id and is verified in the game (actions.py).
"""
from __future__ import annotations

import math
import re
import time

from zeus5 import dsl

from zeus12.tools12 import LOC

from .creative import DESIGNER_V14, designer_payload_extra
from .library import CompositionLibrary
from .sites import purpose_of

BKEY = re.compile(r"\b(B\d{1,5})\b")
KKEY = re.compile(r"\b(K\d{1,5})\b")
OP_WORDS = re.compile(r"\b(operation|op\b|next op|large op|big op|multi[- ]?stage|mission for (the )?players|campaign)\b", re.I)
LOG = [lambda *a: None]
PROMPTS: dict = {}          # filled by the app: designer system text parts (kept in one place, zeus_v014.py)

T14 = {
    "sites": {"description": "MEASURED places near somewhere for a purpose (checkpoint, roadblock, ambush, camp, hideout, outpost, hq, fob, mortar, "
                             "aa, sniper, lz, staging, market, medical, supplies, hostage, intel, building). Returns 3-5 'site:X..' ids with what "
                             "is there (free radius, road width, distance to houses). Use them instead of inventing positions.",
              "input_schema": {"type": "object", "properties": {"near": LOC, "purpose": {"type": "string"}, "count": {"type": "integer"},
                                                                "min_m": {"type": "number"}, "max_m": {"type": "number"}},
                               "required": ["near", "purpose"]}},
    "compositions": {"description": "Hand-made scenes (ZEC / ALiVE library, Eden / workshop imports) that fit a request: checkpoint, roadblock, camp, "
                                    "outpost, hq, fort, mortar, aa, medical, supply cache, fuel, comms, helipad, crash site... Returns ids + size.",
                     "input_schema": {"type": "object", "properties": {"want": {"type": "string"}, "side": {"type": "string"},
                                                                       "size": {"type": "string", "enum": ["small", "medium", "large"]}},
                                      "required": ["want"]}},
    "build_scene": {"description": "BUILD A SCENE that looks hand-made: a composition (id from compositions, or words like 'checkpoint', "
                                         "'insurgent camp', 'mortar pit') fitted to a site (site:X.. from sites, or a place - a site is found), "
                                         "spawned, checked (floating / inside houses) and repaired; guards go into towers, gates and guns. "
                                         "Hostile scenes are built out of the players' sight. people: 0 none, -1 auto, n.",
                          "input_schema": {"type": "object", "properties": {"want": {"type": "string"}, "at": LOC, "side": {"type": "string"},
                                                                            "people": {"type": "integer"}, "size": {"type": "string"},
                                                                            "description": {"type": "string"}},
                                           "required": ["want", "at"]}},
    "look": {"description": "Look through the host's screen: a screenshot checked by the vision model (only when the host is in the game and "
                            "looking that way). key = a scene to check and repair; otherwise a question about what he sees.",
             "input_schema": {"type": "object", "properties": {"question": {"type": "string"}, "key": {"type": "string"}}, "required": ["question"]}},
    "passive": {"description": "Make an ENEMY group passive (hold fire, weapons lowered, won't engage), parley (passive + the leader faces the "
                               "players and talks - direct chat reaches him), or hostile again. For tense talks, surrenders that need "
                               "negotiating, checkpoints that let people through.",
                "input_schema": {"type": "object", "properties": {"group": {"type": "string"}, "mode": {"type": "string", "enum": ["passive", "parley", "hostile"]},
                                                                  "reason": {"type": "string"}}, "required": ["group", "mode"]}},
    "set_faction": {"description": "A side (east / west / independent) uses a loaded faction from now on: 'rhs russian', 'rhs us army', "
                                   "'insurgents', 'vanilla', or an exact faction class. Squads, set guards, gunners and vehicles follow.",
                    "input_schema": {"type": "object", "properties": {"side": {"type": "string", "enum": ["east", "west", "independent"]},
                                                                      "faction": {"type": "string"}}, "required": ["side", "faction"]}},
    "build_course": {"description": "A race course on flat open ground (airfield, runway, field): an oval of cones with tyre walls, a slalom, "
                                    "start / finish flags. For karting / racing for fun.",
                     "input_schema": {"type": "object", "properties": {"near": LOC, "length": {"type": "number"}, "width": {"type": "number"},
                                                                       "heading": {"type": "number"}}, "required": ["near"]}},
    "describe_building": {"description": "The measured truth about a building (storeys, size, kind) - use before describing one to players.",
                          "input_schema": {"type": "object", "properties": {"building": {"type": "string"}}, "required": ["building"]}},
}


def patch_schemas14(T):
    if "design_operation" in T:
        T["design_operation"]["description"] += (" V014: concept first, measured sites, hand-made scenes, consequences; tell the players "
                                                 "right away that it is being planned.")


class Tools14:
    # ------------------------------------------------------------------ plumbing: action ids, record, pacing
    def run(self, name, args, agent_name="director") -> str:
        acts = self.ctx.get("actions")
        a = acts.begin(name, args, agent_name) if acts is not None else None
        out = super().run(name, args, agent_name)
        if acts is not None:
            acts.end(a, out)
        if a is not None and not str(out).startswith(("REFUSED", "INVALID", "FAILED")) and agent_name not in ("operator", "shortcut"):
            p = self.ctx.get("pacing")
            if p is not None and name in ("spawn_units", "place_units", "ied", "build_scene", "place_composition", "build_set", "smite"):
                p.intervened(name)
        return out

    @property
    def comps(self) -> CompositionLibrary:
        c = self.ctx.get("comps")
        if c is None:
            c = CompositionLibrary(extra_dirs=(self.cfg.get("compositions") or {}).get("dirs"), log=LOG[0])
            self.ctx["comps"] = c
        return c

    def _world(self) -> str:
        return str(self.ctx.get("world_name") or (self.cfg.get("world") or "altis")).lower()

    # ------------------------------------------------------------------ class search: a vehicle is a vehicle
    def _class_for(self, what, kind):
        if kind == "any":
            cls, dn, raw = super()._class_for(what, "vehicle")
            if cls:
                return cls, dn, raw
            return super()._class_for(what, "object")
        return super()._class_for(what, kind)

    # ------------------------------------------------------------------ sites
    def t_sites(self, a, who):
        db = self.ctx.get("sites")
        if db is None:
            return "INVALID: site database off"
        pos = self._loc(a["near"])
        rows = db.query(pos, a.get("purpose") or "any", n=max(1, min(6, int(a.get("count") or 4))), min_m=float(a.get("min_m") or 0),
                        max_m=float(a.get("max_m") or 1200))
        if not rows:
            return f"NO_SITES: nothing measured fits '{a.get('purpose')}' near {a['near']} - widen max_m or use another purpose"
        return "\n".join(db.describe(s) for s in rows)

    # ------------------------------------------------------------------ compositions
    def t_compositions(self, a, who):
        rows = self.comps.search(a["want"], a.get("side") or "east", a.get("size") or "", self._world(), n=6)
        if not rows:
            return f"NO_MATCH: no composition fits {a['want']!r} (library {len(self.comps)} scenes)"
        return "\n".join(CompositionLibrary.line(c) for c in rows)

    def t_build_scene(self, a, who):
        side = str(a.get("side") or "east").lower()
        want = str(a["want"])
        lib = self.comps
        cands = [lib.get(want)] if lib.get(want) else lib.search(want, side, a.get("size") or "", self._world(), n=4)
        cands = [c for c in cands if c]
        if not cands:
            return f"NO_MATCH: no composition fits {want!r} - try other words (compositions tool lists them)"
        db = self.ctx.get("sites")
        at = a["at"]
        site = db.site(at) if (db is not None and isinstance(at, str) and at.lower().startswith("site:x")) else None
        spots = []
        if site:
            spots = [(site["pos"], site)]
        else:
            base = self._loc(at, a)
            purpose = purpose_of(want)
            if db is not None and purpose != "any":
                spots = [(s["pos"], s) for s in db.query(base, purpose, n=3, max_m=600)]
            spots.append((list(base[:2]), None))
        tried = []
        for c in cands[:3]:
            for pos, s in spots[:3]:
                mode = "road" if s and s["kind"] in ("road", "junction") else "open"
                if not self._hq_ok(pos, who):
                    tried.append(f"{c['id']} @ {pos}: too close to HQ")
                    continue
                objs = CompositionLibrary.objects_sqf(c)
                r = self._q(f"[{dsl.sqf_str(c['name'])}, {dsl.sqf_value(objs)}, {dsl.sqf_value([round(pos[0]), round(pos[1])])}, "
                            f"{float(s['dir']) if s and s['kind'] == 'road' else -1}, {dsl.sqf_str(mode)}, {dsl.sqf_str(side)}, "
                            f"{'true' if self.god(who) else 'false'}, {int(a.get('people', -1))}, 40] call AIZ14_fnc_compPlace", spawn=True, timeout=60)
                if isinstance(r, dict) and r.get("ok"):
                    key = r["key"]
                    desc = a.get("description") or f"{c['name']} ({want})"
                    self._register("ambience", key, c["name"], desc, "scene", side, r["pos"], str(at))
                    if r.get("group"):
                        self._register("squad", r["group"], f"{c['name']} guards", f"guards of the {c['name']} ({side})", "scene", side, r["pos"], str(at),
                                       alive=r.get("guards"))
                    if s and db is not None:
                        db.mark_used(s["id"], key)
                    off = self.ctx.get("ambience")
                    if off is not None and hasattr(off, "placed"):
                        with off._lock:
                            off.placed.append({"template": f"comp:{c['id']}", "pos": r["pos"], "key": key, "area": str(at), "objects": r.get("placed", 0),
                                               "t": time.time(), "set": True})
                    v = self.ctx.get("vision")
                    if v is not None:
                        v.scene_built(key, c["name"], r["pos"])
                    self._attach(who, objects=key, **({"group": r["group"]} if r.get("group") else {}))
                    notes = []
                    if r.get("shift", 0) >= 4:
                        notes.append(f"fitted {r['shift']} m from the asked spot")
                    if r.get("dropped"):
                        notes.append(f"{r['dropped']} small props left out (no room)")
                    if r.get("fixed"):
                        notes.append(f"{r['fixed']} objects put back on the ground")
                    return (f"scene {key} built: {c['name']} ({len(c['objects'])} objects in the plan, {r['placed']} placed), facing {r['dir']}, at "
                            f"{r['pos']}{' (site:' + s['id'] + ')' if s else ''}" + (f", {r['guards']} guards in group {r['group']}" if r.get("group") else "")
                            + (f" [{'; '.join(notes)}]" if notes else ""))
                tried.append(f"{c['id']} @ {[round(pos[0]), round(pos[1])]}: {(r or {}).get('code') if isinstance(r, dict) else str(r)[:60]}")
        return "NO_SPOT: " + " | ".join(tried[:5])

    def _hq_ok(self, pos, who) -> bool:
        base = getattr(self.state, "base", None)
        if not base or self.god(who):
            return True
        try:
            return math.dist(pos[:2], base[:2]) >= self._hq_min() * 0.8
        except Exception:  # noqa: BLE001
            return True

    # ------------------------------------------------------------------ look / passive / factions / course / building
    def t_look(self, a, who):
        v = self.ctx.get("vision")
        if v is None:
            return "INVALID: vision is off (config vision.enabled)"
        return v.look(a["question"], a.get("key"))

    def t_passive(self, a, who):
        r = self._q(f"[{dsl.sqf_str(a['group'])}, {dsl.sqf_str(a['mode'])}] call AIZ14_fnc_passive", timeout=8)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        pas = self.ctx.setdefault("passive", set())
        if a["mode"] == "hostile":
            pas.discard(a["group"])
            return f"{a['group']} is hostile again ({r.get('men')} men)"
        pas.add(a["group"])
        if a["mode"] == "parley":
            return (f"{a['group']} holds fire, weapons lowered; their leader {r.get('name')} ({r.get('leader')}) faces the players and will talk "
                    f"(direct chat). passive(..., hostile) ends it.")
        return f"{a['group']} is passive: holds fire, weapons lowered ({r.get('men')} men). passive(..., hostile) ends it."

    def t_set_faction(self, a, who):
        f = self.ctx.get("factions")
        if f is None:
            return "INVALID: factions off"
        return f.apply(a["side"], a["faction"])

    def t_build_course(self, a, who):
        pos = self._loc(a["near"])
        db = self.ctx.get("sites")
        if db is not None:
            rows = db.query(pos, "lz", n=1, max_m=600)
            if rows and rows[0]["freeR"] >= 24:
                pos = rows[0]["pos"]
        r = self._q(f"[{dsl.sqf_value([round(pos[0]), round(pos[1])])}, {float(a.get('heading') or 0)}, {float(a.get('length') or 300)}, "
                    f"{float(a.get('width') or 70)}] call AIZ14_fnc_course", spawn=True, timeout=30)
        if not (isinstance(r, dict) and r.get("ok")):
            return f"FAILED: {r}"
        self._register("ambience", r["key"], "race course", "race course: cones, tyre walls, slalom, start / finish", "fun", "", pos, str(a["near"]))
        return f"race course {r['key']} laid out ({r['objects']} pieces) at {[round(pos[0]), round(pos[1])]}, start line at {r['start']}"

    def t_describe_building(self, a, who):
        b = a["building"]
        arg = dsl.sqf_str(b) if not isinstance(b, list) else dsl.sqf_value(b)
        if isinstance(b, str) and not re.match(r"^[A-Z]\d+$", b):
            arg = dsl.sqf_value(list(self._loc(b)[:2]))
        r = self._q(f"[{arg}] call AIZ14_fnc_bldText", timeout=6)
        return f"{b}: {r['text']} at {r['pos']}" if isinstance(r, dict) and r.get("ok") else f"FAILED: {r}"

    def _measured(self, out: str) -> str:
        notes = []
        for k in list(dict.fromkeys(BKEY.findall(str(out))))[:3]:
            r = self._q(f'["{k}"] call AIZ14_fnc_bldText', timeout=5)
            if isinstance(r, dict) and r.get("ok") and r.get("text"):
                notes.append(f"{k} = {r['text']}")
        for k in list(dict.fromkeys(KKEY.findall(str(out))))[:2]:
            r = self._q(f'["{k}"] call AIZ14_fnc_floorOf', timeout=5)
            if isinstance(r, dict) and r.get("ok") and r.get("text"):
                notes.append(f"{k} is on the {r['text']}")
        if not notes:
            return out
        return out + "\nMEASURED (say only this about the building - no colours or sizes from names): " + "; ".join(notes)

    def t_find_building(self, a, who):
        return self._measured(super().t_find_building(a, who))

    def t_garrison_building(self, a, who):
        return self._measured(super().t_garrison_building(a, who))

    def t_hostage_situation(self, a, who):
        return self._measured(super().t_hostage_situation(a, who))

    def t_place_intel(self, a, who):
        return self._measured(super().t_place_intel(a, who))

    # ------------------------------------------------------------------ people
    def t_puppet(self, a, who):
        out = super().t_puppet(a, who)
        if "NOT MOVING" in str(out) and a.get("npc"):
            r = self._q(f"[{dsl.sqf_str(a['npc'])}] call AIZ14_fnc_unstick", timeout=6)
            LOG[0]("warn", f"puppet {a['npc']} stuck ({(r or {}).get('was') if isinstance(r, dict) else r}) - unstuck, trying again")
            out = super().t_puppet(a, who)
        return out

    def t_npc_say(self, a, who):
        out = super().t_npc_say(a, who)
        if str(out).startswith(("REFUSED", "INVALID", "FAILED", "skipped")):
            return out
        p = self.ctx.get("pacing")
        if p is not None:
            p.npc_chat()
        key = a.get("npc") or (self.ctx.get("current_npc") or {}).get(a.get("player") or who, "") or ""
        name = key
        reg = self.ctx.get("registry")
        if reg is not None and key:
            try:
                ent = reg.entity(key) or {}
                name = ent.get("name") or key
            except Exception:
                pass
        cm = self.ctx.get("claims")
        if cm is not None:
            note = cm.after_npc_line(key, name, a.get("message", ""))
            if note:
                out += f"\n{note}"
        rec = self.ctx.get("oprecord")
        if rec is not None and rec.active:
            rec.told(f"NPC {name}", a.get("message", ""))
        return out

    def t_radio(self, a, who):
        out = super().t_radio(a, who)
        rec = self.ctx.get("oprecord")
        if rec is not None and not str(out).startswith(("REFUSED", "INVALID", "FAILED")):
            rec.told("HQ", a.get("message", ""))
        return out

    def t_gm_say(self, a, who):
        out = super().t_gm_say(a, who)
        rec = self.ctx.get("oprecord")
        if rec is not None and not str(out).startswith(("REFUSED", "INVALID", "FAILED")):
            rec.told("Zeus", a.get("message", ""))
        return out

    # ------------------------------------------------------------------ operations
    def t_assign_task(self, a, who):
        if OP_WORDS.search(f"{a.get('goal', '')} {a.get('details', '')}") and a.get("kind") == "deploy" and not self.god(who) \
                and self.ctx.get("phases") is not None and not (self.memory.operation or {}):
            return ("USE design_operation: this is an OPERATION (concept, phases, scenes, briefing) - design_operation builds and briefs it "
                    "in about a minute. assign_task is for single jobs inside an operation.")
        return super().t_assign_task(a, who)

    def t_design_operation(self, a, who):
        runner = self.ctx.get("phases")
        if runner is None:
            return "INVALID: mission designer switched off - set up the operation with place_units/set_objective"
        area_pos = self._loc(a["area"])
        # the players hear at once that it is being planned (V013: 10 silent minutes, "did u finish?")
        self.run("radio", {"message": "Copy. Planning it now - give me about a minute, then you get the brief."}, "designer")
        pls = self.state.players()
        diff = a.get("difficulty") or "normal"
        budget = {"easy": 16, "normal": 28, "hard": 44}.get(diff, 28) + 6 * max(0, len(pls) - 1)
        near = self.state.places_near(area_pos, 8)
        db = self.ctx.get("sites")
        site_lines = []
        if db is not None:
            try:
                for purpose in ("camp", "checkpoint", "outpost", "mortar", "staging", "hostage"):
                    site_lines += [db.describe(s) for s in db.query(area_pos, purpose, n=2, max_m=900)]
            except Exception as e:  # noqa: BLE001
                LOG[0]("warn", f"design: sites unavailable ({e})")
        hist = self.ctx.get("ops_history")
        payload = {"area": a["area"], "area_pos": area_pos, "minutes": a.get("minutes") or 20, "brief": a["brief"],
                   "difficulty": diff, "players": [{"name": p.get("name"), "pos": p.get("pos")} for p in pls],
                   "enemy_unit_budget": budget,
                   "nearby_places": [{"name": n, "type": ty, "distance_m": int(d), "bearing_from_area": int(b)} for d, n, ty, _, b in near],
                   "hq": self.state.base}
        if hist is not None:
            payload.update(designer_payload_extra(hist, site_lines))
        sysmsg = PROMPTS.get("designer", "") + (PROMPTS.get("designer_buildings", "") if self.feat("buildings") else "") + PROMPTS.get("designer_v12", "") + DESIGNER_V14
        t0 = time.time()
        try:
            plan, usage = self.ctx["client"].json_call("role:designer", sysmsg, payload, self.cfg.get("designer_max_tokens", 4000),
                                                       temperature=self.cfg.get("temperatures", {}).get("designer"))
        except Exception as e:
            try:
                plan, usage = self.ctx["client"].json_call("role:designer", sysmsg + "\nHARD LIMIT: 3 phases, 8 elements, no descriptions longer than "
                                                           "10 words, concepts one line each.", payload, 3000, temperature=0.6)
            except Exception as e2:
                return f"FAILED: designer call failed ({e}; retry: {e2}) - set it up by hand: sites + build_scene + place_units + set_objective"
        self.ctx["trace"].record("designer", "design_operation", [], time.time() - t0, usage.get("input_tokens", 0),
                                 usage.get("output_tokens", 0), usage.get("model", "deepseek-flash"), cached=usage.get("cache_read_input_tokens", 0))
        from .ops14 import validate_plan14  # noqa: PLC0415
        try:
            start = self.state.resolve("players") or self.state.base
            plan, warns = validate_plan14(plan, self.state.resolve, budget, route_from=start if self.feat("encounters") else None, route_to=area_pos)
        except Exception as e:  # noqa: BLE001
            return f"FAILED: plan unusable ({e}) - set it up by hand"
        name = plan.get("name") or f"Operation {a['area']}"
        if not plan.get("briefing"):          # V015: the model left it out -> the players still get a brief (V014: crash, no brief)
            plan["briefing"] = str(plan.get("story") or plan.get("concept") or a["brief"])[:380]
        plan["story"] = str(plan.get("story") or plan.get("concept") or a["brief"])
        self.memory.start_operation(name, a["area"], float(a.get("minutes") or 0), plan.get("story") or a["brief"])
        self.memory.operation["area_pos"] = area_pos
        fac = self.ctx.get("factions")
        fac_notes = []
        if fac is not None and isinstance(plan.get("factions"), dict):
            for role, side in (("enemy", "east"), ("friendly", "west")):
                w = str(plan["factions"].get(role) or "").strip()
                if w and w.lower() not in ("default", "none", ""):
                    fac_notes.append(fac.apply(side, w)[:120])
        rec = self.ctx.get("oprecord")
        if rec is not None:
            rec.start(plan, a["area"], area_pos)
        if hist is not None:
            hist.add(plan, a["area"])
        runner.load(plan)
        LOG[0]("op", f"OPERATION {name} ({plan.get('type', 'raid')}): {len(plan['phases'])} phases, {plan['units']} enemy units planned"
                     + (f" - concept: {str(plan.get('concept'))[:100]}" if plan.get("concept") else ""))
        results = []
        for ph in runner.due():
            ph["deployed"] = True
            results += runner.deploy(ph) or []
        if plan.get("briefing"):
            self.run("radio", {"message": plan["briefing"][:380]}, "designer")
        failed = rec.failed() if rec is not None else []
        return (f"operation '{name}' designed and phase 1 deployed ({len(results)} elements). Concept: {str(plan.get('concept') or '-')[:140]}. Phases: "
                + " | ".join(f"{ph['name']} [{ph['trigger']}]" for ph in plan["phases"])
                + (f". Factions: {'; '.join(fac_notes)}" if fac_notes else "")
                + (f". FAILED elements (REDESIGN them, don't announce them): {'; '.join(e['type'] + ' ' + e['desc'][:40] + ': ' + e['why'][:60] for e in failed)}" if failed else "")
                + (f". Warnings: {'; '.join(warns[:4])}" if warns else "") + ". Later phases deploy automatically.")
