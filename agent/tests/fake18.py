"""A small fake Arma for V018 controller tests: keys, objectives, people, markers, landmarks, players, events.
Offline only - it answers the queries the controller and its tools make, it does not simulate the game."""
from __future__ import annotations

import json
import math
import re
import threading

HQ = [15170, 17350]
TELOS = [16100, 17250]
CHURCH = [16470, 17140]                       # the real church, ~250 m from the houses the designer picked
HOUSES = [16210, 17200]


class FakeGame:
    def __init__(self):
        self.seq = 100
        self.objs: dict = {}           # key -> {pos, name, alive, kind}
        self.objectives: dict = {}     # id -> {id, name, pos, state}
        self.markers: dict = {}        # name -> pos
        self.landmarks = [["church", CHURCH, "Land_Church_01_V1_F", 9, "L16470_17140"], ["house", HOUSES, "Land_i_House_Big_01_V1_F", 8, "L1"]]
        self.players = [{"uid": "7656119", "name": "mahdi", "side": "WEST", "group": "Alpha 1-1", "role": "Rifleman", "vehicle": "", "seat": "",
                         "alive": True, "pilot_slot": False, "medic": False, "engineer": False, "explosives": False}]
        self.busy_once: set = set()    # element roles whose first call times out AFTER spawning
        self.deploys: list = []
        self.hostage_default_name = "Petros Ioannou"
        self.marker_drop: set = set()  # marker names the game "loses"

    def key(self, prefix, pos, name="", kind="man"):
        self.seq += 1
        k = f"{prefix}{self.seq}"
        self.objs[k] = {"pos": list(pos[:2]), "name": name, "alive": True, "kind": kind}
        return k

    # ------------------------------------------------------------------ the bridge
    def q(self, expr):
        if "AIZ18_fnc_keySeq" in expr:
            return self.seq
        if "AIZ18_fnc_keysSince" in expr:
            m = re.search(r"\[(\d+), \[(-?\d+), (-?\d+)\], (\d+)\]", expr)
            seq, x, y, r = int(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4))
            keys = [k for k, o in self.objs.items() if int(k[1:]) > seq and math.dist(o["pos"], [x, y]) < r]
            return {"ok": True, "keys": keys}
        if "AIZ18_fnc_landmarks" in expr:
            return {"ok": True, "found": self.landmarks}
        if "AIZ18_fnc_markers" in expr:
            names = json.loads(expr[expr.index("["):expr.index("]") + 1].replace("[[", "["))
            return {"ok": True, "markers": [[n, self.markers[n]] for n in names if n in self.markers and n not in self.marker_drop]}
        if "AIZ18_fnc_entities" in expr:
            keys = json.loads(re.search(r"\[(\[.*\])\]", expr).group(1))
            out = []
            for k in keys:
                o = self.objs.get(k)
                out.append({"key": k, "exists": bool(o), "alive": bool(o and o["alive"]), "name": (o or {}).get("name", ""),
                            "pos": (o or {}).get("pos")})
            return {"ok": True, "items": out}
        if "AIZ18_fnc_roster" in expr:
            return {"ok": True, "players": [dict(p) for p in self.players]}
        if "AIZ11_fnc_mapDraw" in expr:
            for m in re.finditer(r'\["(aiz11_[a-z0-9_]+)",[^\[]*?\[(-?\d+),(-?\d+)\]', expr):
                self.markers[m.group(1)] = [int(m.group(2)), int(m.group(3))]
            return {"ok": True, "drawn": len(self.markers)}
        if "AIZ5_fnc_findVehicles" in expr:
            return {"ok": True, "vehicles": [{"vehicle": "V1", "name": "UH-1H", "side": "WEST"}]}
        if "AIZ16_fnc_keyInfo" in expr:
            k = re.search(r'"([A-Z]\d+)"', expr).group(1)
            o = self.objs.get(k)
            return {"ok": True, "pos": o["pos"] + [10], "r": 3, "name": o["name"] or k, "cls": "x", "veh": True, "dir": 0} if o else {"ok": False}
        return {"ok": True}


class FakeRunner:
    """Stands in for PhaseRunner14: one call deploys one element in the fake game."""
    def __init__(self, game: FakeGame, state):
        self.game, self.state = game, state
        self.on_phase = None
        self.plan = None
        self.controlled = False

    def load(self, plan):
        self.plan = plan

    def clear(self):
        self.plan = None

    def active(self):
        return self.plan is not None

    def deploy(self, ph):
        g = self.game
        out = []
        for e in ph["elements"]:
            ty = e["type"]
            g.deploys.append((ty, e.get("name") or e.get("informant_name") or e.get("id")))
            if ty == "objective":
                g.objectives[e["id"]] = {"id": e["id"], "name": e.get("name"), "pos": list(e["pos"][:2]), "state": "active"}
                r = f"objective {e['id']} set at {e['pos'][:2]}"
            elif ty == "hostage":
                k = g.key("N", e["pos"], g.hostage_default_name)
                r = f"hostage {k} held in a house at {e['pos'][:2]} with 2 guards"
            elif ty == "civilians":
                gk = g.key("P", e["pos"], "", "group")
                nk = g.key("N", e["pos"], e.get("informant_name") or "Kostas")
                self.state.npcs[nk] = {"name": e.get("informant_name") or "Kostas"}
                r = f"placed group {gk}: 1 units; civilians: {nk}={e.get('informant_name') or 'Kostas'}"
            elif ty == "composition":
                k = f"C{g.seq + 1}"
                g.seq += 1
                g.objs[k] = {"pos": list(e["pos"][:2]), "name": "scene", "alive": True, "kind": "scene"}
                r = f"scene {k} built: Checkpoint (35 objects)"
            elif ty == "intel":
                k = g.key("K", e["pos"], "documents", "intel")
                r = f"intel {k} (documents) placed"
            elif ty == "stronghold":
                k = g.key("P", e["pos"], "", "group")
                r = f"{k} garrisoned"
            else:
                r = "ok"
            if ty in g.busy_once:
                g.busy_once.discard(ty)
                r = "FAILED: {'ok': False, 'error': 'mission busy - no answer in time'}"
            out.append(f"{ty}: {r}")
        return out


class FakeState:
    def __init__(self, game: FakeGame):
        self.game = game
        self._lock = threading.RLock()
        self.npcs: dict = {}
        self.transports: dict = {}
        self.base = HQ
        self.pos = {"mahdi": list(HQ)}
        self.places = [["Telos", "village", TELOS], ["Gravia", "town", [14500, 17700]]]

    def ready(self):
        return True

    def players(self):
        return [{"name": p["name"], "pos": list(self.pos.get(p["name"], HQ))} for p in self.game.players]

    def objectives(self):
        return list(self.game.objectives.values())

    def ensure_base(self):
        return HQ

    def places_near(self, pos, n=6):
        out = []
        for name, ty, p in self.places:
            d = math.dist(pos[:2], p[:2])
            b = (math.degrees(math.atan2(p[0] - pos[0], p[1] - pos[1])) + 360) % 360
            out.append((d, name, ty, p, b))
        return sorted(out)[:n]

    def resolve(self, v, *a):
        for name, _ty, p in self.places:
            if str(v).lower() == name.lower():
                return list(p)
        if str(v).upper() == "HQ":
            return list(HQ)
        return None


class FakeTools:
    def __init__(self, game: FakeGame, state: FakeState, plan_factory):
        self.game, self.state = game, state
        self.said: list = []
        self.plan_factory = plan_factory
        self.plan_calls = 0
        self.runs: list = []
        self.bridge = self

    def query(self, expr, timeout=None, spawn=False):
        return self.game.q(expr)

    def _q(self, expr, spawn=False, timeout=None):
        return self.game.q(expr)

    def _key_info(self, k):
        return self.game.q(f'["{k}"] call AIZ16_fnc_keyInfo')

    def plan_operation(self, a):
        self.plan_calls += 1
        return self.plan_factory(a), []

    def run(self, name, args, who="director"):
        self.runs.append((name, args, who))
        if name in ("radio", "gm_say"):
            self.said.append((name, args.get("message"), args.get("player")))
            return "radio sent (1 on net)" if name == "radio" else "shown"
        if name == "brief_npc":
            o = self.game.objs.get(args["npc"])
            if o and args.get("name"):
                o["name"] = args["name"]
            return f"{args['npc']} is now {args.get('name')}"
        if name == "transport":
            return f"transport TR1: UH-1H ({args.get('vehicle')}) tasked"
        return "ok"


class FakeClient:
    def __init__(self, premise: dict):
        self.premise = premise
        self.calls: list = []

    def json_call(self, role, system, payload, max_tokens, temperature=None):
        self.calls.append((role, system[:40], payload))
        p = dict(self.premise)
        if "CHANGE_REQUEST" in payload:
            p["title"] = p["title"] + " (revised)"
        return p, {"input_tokens": 10, "output_tokens": 10}


PREMISE = {"title": "Operation Lost Teacher", "type": "rescue", "area": "Telos", "minutes": 30,
           "premise": "A schoolteacher was taken by a CSAT cell in Telos.", "player_goal": "Free him and bring him to HQ.",
           "mandatory": [], "characters": [{"name": "Nikos Pappas", "role": "informant", "where_hint": "shopkeeper"},
                                           {"name": "Yannis Doukas", "role": "hostage", "where_hint": "the teacher"}],
           "objectives": [{"id": "O1", "intent": "Free the teacher", "kind": "rescue", "prereq": []},
                          {"id": "O2", "intent": "Bring him to HQ", "kind": "extract", "prereq": ["O1"]}],
           "insertion": "ground", "factions": {}, "beats": [{"purpose": "information", "idea": "a damaged car with a witness"}]}


def designer_plan(a):
    """What the V016 designer did: a church in the text, houses in the coordinates, and two ghosts in the brief."""
    return {"name": "Operation Telos", "area_pos": list(TELOS), "type": "rescue",
            "briefing": "The cell runs Telos from the old church. A nervous baker named Marek knows the guards - talk to Marek at the market.",
            "story": "The cell holds the teacher in the old church.",
            "phases": [{"name": "Into town", "trigger": "start", "elements": [
                {"type": "objective", "id": "OBJ1", "name": "The old church", "pos": list(HOUSES), "radius": 120, "kind": "clear"},
                {"type": "hostage", "pos": list(HOUSES), "building": "church", "guards": 2, "name": ""},
                {"type": "radio", "message": "Good luck."}]},
                {"name": "Counter-attack", "trigger": "after_minutes:10", "elements": [
                    {"type": "stronghold", "pos": [16300, 17300], "building": "house", "side": "east", "count": 4}]}]}
