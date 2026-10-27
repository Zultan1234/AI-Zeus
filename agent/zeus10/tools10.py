"""V010 tools for the Director: the shortcut's permission list, tactics overrides and 14 prebuilt skills.

Every skill is ONE fixed SQF function in aizeus10.sqf with a few parameters, so it runs fast and the same way every
time (the Director rarely needs the skill builder for these any more)."""
from __future__ import annotations

from zeus5 import dsl


def _sch(props, req=None):
    return {"type": "object", "properties": props, "required": req or []}


LOC = {"type": "string", "description": "town, 'player:<name>', 'HQ', 'grid:162172', building key 'B12', or '[x,y]'"}
SIDE = {"type": "string", "enum": ["east", "west", "independent"]}
BEHAVIOURS = ["rush", "hunt", "creep", "garrison", "cqb", "camp", "patrol", "assault", "retreat", "artillery", "reset"]

T10 = {
    "set_permissions": {"description": "What players may get from HQ's quick path (vehicles, crates, medics...) during this operation. "
                                       "Only the fields you pass change. vehicles: any | cars | none.",
                        "input_schema": _sch({"vehicles": {"type": "string", "enum": ["any", "cars", "none"]},
                                              "helicopters": {"type": "boolean"}, "crates": {"type": "boolean"},
                                              "resupply": {"type": "boolean"}, "medic": {"type": "boolean"},
                                              "engineers": {"type": "boolean"}, "transport": {"type": "boolean"},
                                              "soldiers": {"type": "boolean"}, "reason": {"type": "string"}}, ["reason"])},
    "group_behaviour": {"description": "Give an existing AI group (key like P3) a tactical behaviour (LAMBS when loaded, else vanilla): "
                                       "rush | hunt | creep | garrison | cqb (clear buildings) | camp | patrol | assault (to a place) | "
                                       "retreat (to a place) | artillery (fire on a place) | reset. The tactics officer then leaves "
                                       "the group alone for 'hold_min' minutes.",
                        "input_schema": _sch({"group": {"type": "string"}, "behaviour": {"type": "string", "enum": BEHAVIOURS},
                                              "location": LOC, "radius": {"type": "number"}, "hold_min": {"type": "number"},
                                              "reason": {"type": "string"}}, ["group", "behaviour", "reason"])},
    "convoy": {"description": "2-4 crewed vehicles drive a real road route (escort front and back); they react when hit.",
               "input_schema": _sch({"from": LOC, "to": LOC, "side": SIDE, "vehicles": {"type": "integer"},
                                     "escort": {"type": "boolean"}, "reason": {"type": "string"}}, ["from", "to", "reason"])},
    "road_ambush": {"description": "A roadblock on a real road + an infantry team hidden on its flank.",
                    "input_schema": _sch({"location": LOC, "side": SIDE, "size": {"type": "integer"}, "reason": {"type": "string"}},
                                         ["location", "reason"])},
    "ied": {"description": "A roadside IED with junk next to it (defusable: explosives specialist / engineer with a toolkit).",
            "input_schema": _sch({"location": LOC, "side": SIDE, "marked": {"type": "boolean"}, "reason": {"type": "string"}},
                                 ["location", "reason"])},
    "minefield": {"description": "A mine area (ap or at), marked with signs and a map area unless marked=false. Never on players.",
                  "input_schema": _sch({"location": LOC, "radius": {"type": "number"}, "count": {"type": "integer"},
                                        "type": {"type": "string", "enum": ["ap", "at"]}, "marked": {"type": "boolean"},
                                        "reason": {"type": "string"}}, ["location", "reason"])},
    "mortar_team": {"description": "Enemy mortar + crew out of sight; when they know where players are, they fire ONE spotting round "
                                   "(HQ warns), then a short barrage near them. 'missions' = how many times (1-3).",
                    "input_schema": _sch({"location": LOC, "side": SIDE, "missions": {"type": "integer"}, "reason": {"type": "string"}},
                                         ["location", "reason"])},
    "sniper_team": {"description": "Sniper + spotter on the highest spot of a tall building near the location; they move after firing.",
                    "input_schema": _sch({"location": LOC, "side": SIDE, "reason": {"type": "string"}}, ["location", "reason"])},
    "qrf": {"description": "Quick reaction force: a truck with infantry leaves from out of sight near 'from', drives to near 'to', "
                           "dismounts and pushes in. Returns an ETA HQ can report.",
            "input_schema": _sch({"from": LOC, "to": LOC, "side": SIDE, "size": {"type": "integer"}, "reason": {"type": "string"}},
                                 ["from", "to", "reason"])},
    "vehicle_patrol": {"description": "An armed vehicle loops between real towns near the location on the roads.",
                       "input_schema": _sch({"location": LOC, "radius": {"type": "number"}, "side": SIDE, "reason": {"type": "string"}},
                                            ["location", "reason"])},
    "hvt": {"description": "High-value target: an officer (named) with bodyguards, moving between buildings every few minutes.",
            "input_schema": _sch({"location": LOC, "side": SIDE, "name": {"type": "string"}, "guards": {"type": "integer"},
                                  "reason": {"type": "string"}}, ["location", "reason"])},
    "downed_aircraft": {"description": "Crash site: wreck, fire, 1-3 injured friendly survivors (hold SPACE to help them up; they then "
                                       "follow and board vehicles), an enemy search party converging, and a task.",
                        "input_schema": _sch({"location": LOC, "enemy_side": SIDE, "survivors": {"type": "integer"},
                                              "reason": {"type": "string"}}, ["location", "reason"])},
    "defend_position": {"description": "Players must hold a place for N minutes; waves come from at most 2 directions and each wave is "
                                       "announced 30 s before (event wave_warning -> HQ).",
                        "input_schema": _sch({"location": LOC, "minutes": {"type": "number"}, "side": SIDE, "waves": {"type": "integer"},
                                              "reason": {"type": "string"}}, ["location", "reason"])},
    "surrender": {"description": "A broken enemy group (key P..) gives up: hands up, captive, weapons on the ground.",
                  "input_schema": _sch({"group": {"type": "string"}, "reason": {"type": "string"}}, ["group", "reason"])},
    "interrogate": {"description": "Adds 'Interrogate' (hold SPACE) to a captive unit (key N..); he then tells the TRUTH about the "
                                   "nearest enemy group and it is marked on the map.",
                    "input_schema": _sch({"unit": {"type": "string"}, "reason": {"type": "string"}}, ["unit", "reason"])},
    "civilian_life": {"description": "Civilians walk around a town (2-10, talkable) and 0-3 cars drive; they flee from gunfire.",
                      "input_schema": _sch({"location": LOC, "radius": {"type": "number"}, "people": {"type": "integer"},
                                            "cars": {"type": "integer"}, "reason": {"type": "string"}}, ["location", "reason"])},
}
META10 = {"set_permissions"}
SKILLS10 = ["convoy", "road_ambush", "ied", "minefield", "mortar_team", "sniper_team", "qrf", "vehicle_patrol", "hvt",
            "downed_aircraft", "defend_position", "surrender", "interrogate", "civilian_life"]


class Tools10:
    """Mixin for the main Tools class (uses its _q, _loc, _register, _attach, _fmt, ctx, cfg, memory)."""

    def _xy(self, loc, a=None):
        p = self._loc(loc, a)
        return dsl.sqf_value([round(p[0]), round(p[1])])

    @staticmethod
    def _s(v) -> str:
        return dsl.sqf_str(str(v))

    def _side(self, a, key="side"):
        return a.get(key) or "east"

    def _skill(self, who, a, sqf, kind, describe, reg=None):
        r = self._q(sqf, timeout=10)
        if isinstance(r, dict) and r.get("ok"):
            self.memory.beat(kind, describe(r)[:100])
            for k_kind, key, name, desc in (reg(r) if reg else []):
                if key:
                    self._register(k_kind, key, name, desc, a.get("reason", ""), a.get("side", a.get("enemy_side", "")),
                                   r.get("pos"), str(a.get("location") or a.get("to") or ""))
            self._attach(who, group=r.get("group") or None)
        return self._fmt(r, describe)

    # ------------------------------------------------------------ control
    def t_set_permissions(self, a, who):
        perm = self.ctx.setdefault("permissions", {})
        changed = {k: v for k, v in a.items() if k != "reason"}
        perm.update(changed)
        self.memory.beat("permissions", f"{changed} ({a.get('reason', '')})"[:100])
        return f"quick-path permissions now: {perm}"

    def t_group_behaviour(self, a, who):
        pos = self._xy(a["location"], a) if a.get("location") else "[]"
        r = self._q(f"[{self._s(a['group'])}, {self._s(a['behaviour'])}, {pos}, {float(a.get('radius') or 300)}] call AIZ10_fnc_groupTask")
        if isinstance(r, dict) and r.get("ok"):
            self._q(f"[{self._s(a['group'])}, {int(float(a.get('hold_min') or 5) * 60)}] call AIZ10_fnc_holdGroup")
            self.memory.beat("group_behaviour", f"{a['group']} {a['behaviour']}")
        return self._fmt(r, lambda r: f"group {r['group']} now: {r['task']} (via {r['via']}); tactics officer holds off "
                                      f"{a.get('hold_min') or 5} min")

    # ------------------------------------------------------------ skills
    def t_convoy(self, a, who):
        sqf = (f"[{self._xy(a['from'])}, {self._xy(a['to'])}, {self._s(self._side(a))}, {int(a.get('vehicles') or 3)}, "
               f"{dsl.sqf_value(bool(a.get('escort', True)))}] call AIZ10_fnc_convoy")
        return self._skill(who, a, sqf, "convoy", lambda r: f"convoy {r['group']} ({len(r['vehicles'])} vehicles) from {r['start']} to "
                           f"{a['to']}, ETA ~{r['eta_s'] // 60} min",
                           lambda r: [("squad", r["group"], "convoy", f"convoy {a['from']} -> {a['to']}")])

    def t_road_ambush(self, a, who):
        sqf = f"[{self._xy(a['location'])}, {self._s(self._side(a))}, {int(a.get('size') or 6)}] call AIZ10_fnc_roadAmbush"
        return self._skill(who, a, sqf, "road_ambush", lambda r: f"road ambush: roadblock {r.get('roadblock')} at {r['road']}, "
                           f"team {r['group']} ({r['units']}) hidden on the flank",
                           lambda r: [("squad", r["group"], "ambush team", f"road ambush at {a['location']}")])

    def t_ied(self, a, who):
        sqf = f"[{self._xy(a['location'])}, {self._s(self._side(a))}, {dsl.sqf_value(bool(a.get('marked', False)))}] call AIZ10_fnc_ied"
        return self._skill(who, a, sqf, "ied", lambda r: f"IED {r['mine']} ({r['class']}) at {r['pos']}",
                           lambda r: [("object", r["mine"], "IED", f"roadside IED near {a['location']}")])

    def t_minefield(self, a, who):
        sqf = (f"[{self._xy(a['location'])}, {float(a.get('radius') or 40)}, {int(a.get('count') or 12)}, "
               f"{self._s(a.get('type') or 'ap')}, {dsl.sqf_value(bool(a.get('marked', True)))}] call AIZ10_fnc_minefield")
        return self._skill(who, a, sqf, "minefield", lambda r: f"minefield: {r['count']} mines at {r['pos']}"
                           + (f", marked ({r['marker']})" if r.get("marker") else ", UNMARKED"))

    def t_mortar_team(self, a, who):
        sqf = f"[{self._xy(a['location'])}, {self._s(self._side(a))}, {int(a.get('missions') or 2)}] call AIZ10_fnc_mortarTeam"
        return self._skill(who, a, sqf, "mortar_team", lambda r: f"mortar team {r['group']} (mortar {r['mortar']}) at {r['pos']}",
                           lambda r: [("squad", r["group"], "mortar team", f"mortar team near {a['location']}")])

    def t_sniper_team(self, a, who):
        sqf = f"[{self._xy(a['location'])}, {self._s(self._side(a))}] call AIZ10_fnc_sniperTeam"
        return self._skill(who, a, sqf, "sniper_team", lambda r: f"sniper team {r['group']} at {r['pos']}, {r['height']} m up",
                           lambda r: [("squad", r["group"], "sniper team", f"sniper + spotter near {a['location']}")])

    def t_qrf(self, a, who):
        sqf = f"[{self._xy(a['from'])}, {self._xy(a['to'])}, {self._s(self._side(a))}, {int(a.get('size') or 6)}] call AIZ10_fnc_qrf"
        return self._skill(who, a, sqf, "qrf", lambda r: f"QRF {r['group']} left {r['start']} in truck {r['vehicle']} for {a['to']}, "
                           f"ETA ~{max(1, r['eta_s'] // 60)} min",
                           lambda r: [("squad", r["group"], "QRF", f"quick reaction force to {a['to']}")])

    def t_vehicle_patrol(self, a, who):
        sqf = f"[{self._xy(a['location'])}, {float(a.get('radius') or 2500)}, {self._s(self._side(a))}] call AIZ10_fnc_vehiclePatrol"
        return self._skill(who, a, sqf, "vehicle_patrol", lambda r: f"vehicle patrol {r['group']} ({r['vehicle']}) route {', '.join(r['route'])}",
                           lambda r: [("squad", r["group"], "vehicle patrol", f"armed patrol {', '.join(r['route'])}")])

    def t_hvt(self, a, who):
        sqf = (f"[{self._xy(a['location'])}, {self._s(self._side(a))}, {self._s(a.get('name') or '')}, {int(a.get('guards') or 3)}] "
               f"call AIZ10_fnc_hvt")
        return self._skill(who, a, sqf, "hvt", lambda r: f"HVT {r['name']} ({r['hvt']}) with guards {r['group']} at {r['pos']}, "
                           f"moves between {r['buildings']} buildings",
                           lambda r: [("character", r["hvt"], r["name"], f"high-value target near {a['location']}"),
                                      ("squad", r["group"], "bodyguards", f"guards of {r['name']}")])

    def t_downed_aircraft(self, a, who):
        sqf = (f"[{self._xy(a['location'])}, {self._s(a.get('enemy_side') or 'east')}, {int(a.get('survivors') or 2)}] "
               f"call AIZ10_fnc_downedAircraft")
        return self._skill(who, a, sqf, "downed_aircraft", lambda r: f"crash site at {r['pos']}: survivors {', '.join(r['survivors'])}, "
                           f"enemy search party {r['enemy_group'] or 'none'}, task {r['task']}",
                           lambda r: [("character", k, "survivor", "injured aircrew at the crash site") for k in r["survivors"]]
                           + [("squad", r["enemy_group"], "search party", "enemies converging on the crash site")])

    def t_defend_position(self, a, who):
        sqf = (f"[{self._xy(a['location'])}, {float(a.get('minutes') or 10)}, {self._s(self._side(a))}, {int(a.get('waves') or 3)}] "
               f"call AIZ10_fnc_defendPosition")
        return self._skill(who, a, sqf, "defend_position", lambda r: f"hold {a['location']} for {a.get('minutes') or 10} min: "
                           f"{r['waves']} waves from bearings {r['directions']}, task {r['task']}")

    def t_surrender(self, a, who):
        r = self._q(f"[{self._s(a['group'])}] call AIZ10_fnc_surrender")
        if isinstance(r, dict) and r.get("ok") and self.reg is not None:
            self.reg.set_state(a["group"], "surrendered", source="director")
        return self._fmt(r, lambda r: f"group {a['group']} surrendered ({len(r['units'])} captives: {', '.join(r['units'][:6])})")

    def t_interrogate(self, a, who):
        r = self._q(f"[{self._s(a['unit'])}] call AIZ10_fnc_interrogate")
        return self._fmt(r, lambda r: f"'Interrogate' added to {a['unit']} - he tells the truth when a player holds SPACE")

    def t_civilian_life(self, a, who):
        sqf = (f"[{self._xy(a['location'])}, {float(a.get('radius') or 150)}, {int(a.get('people') or 6)}, {int(a.get('cars') or 1)}] "
               f"call AIZ10_fnc_civilianLife")
        return self._skill(who, a, sqf, "civilian_life", lambda r: f"civilian life at {r['pos']}: {len(r['civilians'])} people, "
                           f"{r['cars']} car(s)",
                           lambda r: [("character", k, "civilian", f"local at {a['location']}") for k in r["civilians"]])
